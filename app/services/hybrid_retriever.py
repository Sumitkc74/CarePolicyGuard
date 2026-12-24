import json
import math
import os
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from sqlalchemy.orm import Session

from app.db.models import MedicarePolicy
from app.services.grounded_rag import compute_chunk_content_hash, compute_manifest_sha256

# Local biomedical embedding model (SapBERT offline)
_SAPBERT_MODEL_NAME = "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"
_TOKENIZER = None
_MODEL = None
_DEVICE = None
_ONNX_SESSION = None
_ONNX_TOKENIZER = None

_STORE_LOADED = False
_STORE_MATRIX = None
_STORE_LOOKUP: dict[str, int] = {}

_DEFAULT_NPZ_PATH = Path(__file__).resolve().parent.parent / "data" / "embeddings" / "policy_chunks_sapbert.npz"
_DEFAULT_META_PATH = Path(__file__).resolve().parent.parent / "data" / "embeddings" / "policy_chunks_sapbert_meta.json"


def validate_vector_store(
    expected_chunks: Optional[List[Dict[str, Any]]] = None,
    npz_path: Optional[Path] = None,
    meta_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Deterministically validates the persisted SapBERT NPZ vector store and metadata:
    checks file existence, model_name, dimension (768), chunk_count, chunk_ids,
    per-chunk content_sha256, and manifest_sha256.
    """
    import numpy as np

    npz_file = Path(npz_path) if npz_path is not None else _DEFAULT_NPZ_PATH
    meta_file = Path(meta_path) if meta_path is not None else _DEFAULT_META_PATH
    errors: List[str] = []

    if not npz_file.is_file() or not meta_file.is_file():
        return {
            "valid": False,
            "status": "STORE_MISSING",
            "chunk_count": 0,
            "model_name": None,
            "dimension": None,
            "manifest_sha256": None,
            "errors": [f"Missing vector store artifact(s): npz={npz_file.is_file()}, meta={meta_file.is_file()}"],
        }

    try:
        meta = json.loads(meta_file.read_text(encoding="utf-8"))
        with np.load(npz_file, allow_pickle=False) as data:
            embeddings = data["embeddings"]
            chunk_ids = [str(cid) for cid in data["chunk_ids"]]
            npz_manifest = str(data["manifest_sha256"][0]) if "manifest_sha256" in data else None
            npz_hashes = [str(h) for h in data["content_hashes"]] if "content_hashes" in data else None
    except (OSError, ValueError, KeyError) as exc:
        return {
            "valid": False,
            "status": "STORE_CORRUPT",
            "chunk_count": 0,
            "model_name": None,
            "dimension": None,
            "manifest_sha256": None,
            "errors": [f"Failed to read vector store: {exc}"],
        }

    model_name = meta.get("model_name")
    dimension = meta.get("dimension")
    chunk_count = meta.get("chunk_count")
    meta_manifest = meta.get("manifest_sha256")
    meta_chunks = meta.get("chunks", [])

    if model_name != _SAPBERT_MODEL_NAME:
        errors.append(f"Model mismatch: expected {_SAPBERT_MODEL_NAME}, got {model_name}")
    if dimension != 768 or embeddings.ndim != 2 or embeddings.shape[1] != 768:
        errors.append(f"Dimension mismatch: expected 768, meta={dimension}, shape={getattr(embeddings, 'shape', None)}")
    if chunk_count != len(chunk_ids) or embeddings.shape[0] != len(chunk_ids) or len(meta_chunks) != len(chunk_ids):
        errors.append(
            f"Chunk count mismatch: meta={chunk_count}, npz_ids={len(chunk_ids)}, matrix={embeddings.shape[0]}, meta_chunks={len(meta_chunks)}"
        )
    if not meta_manifest or not npz_manifest or meta_manifest != npz_manifest:
        errors.append("Manifest SHA-256 missing or mismatched between NPZ and metadata.")

    if expected_chunks is not None:
        expected_ids = [f"{c.get('policy_id', '')}::{c.get('section', '')}" for c in expected_chunks]
        if len(expected_ids) != len(chunk_ids) or expected_ids != chunk_ids:
            errors.append(
                f"Expected chunk IDs mismatch (expected {len(expected_ids)}, store has {len(chunk_ids)})."
            )
        else:
            expected_hashes = [compute_chunk_content_hash(c.get("content", "")) for c in expected_chunks]
            meta_hashes = [mc.get("content_sha256") for mc in meta_chunks]
            if meta_hashes != expected_hashes or (npz_hashes is not None and npz_hashes != expected_hashes):
                errors.append("Chunk content SHA-256 mismatch (store is stale relative to active policy chunks).")
            expected_manifest = compute_manifest_sha256(_SAPBERT_MODEL_NAME, 768, expected_chunks)
            if meta_manifest != expected_manifest:
                errors.append("Manifest SHA-256 mismatch against expected policy chunks.")

    status = "VALID" if not errors else "STORE_INVALID"
    return {
        "valid": not errors,
        "status": status,
        "chunk_count": len(chunk_ids),
        "model_name": model_name,
        "dimension": dimension,
        "manifest_sha256": meta_manifest,
        "errors": errors,
    }


def _get_sapbert_model():
    """Lazy loader for local SapBERT model with offline guarantee."""
    global _TOKENIZER, _MODEL, _DEVICE
    if _MODEL is None:
        import torch
        from transformers import AutoModel, AutoTokenizer
        _DEVICE = torch.device("cuda" if torch.cuda.is_available() else "cpu")
        _TOKENIZER = AutoTokenizer.from_pretrained(_SAPBERT_MODEL_NAME, local_files_only=True)
        _MODEL = AutoModel.from_pretrained(_SAPBERT_MODEL_NAME, local_files_only=True)
        _MODEL.to(_DEVICE)
        _MODEL.eval()
    return _TOKENIZER, _MODEL, _DEVICE


def embedding_backend() -> str:
    """EMBEDDING_BACKEND=onnx selects the slim ONNX SapBERT runtime
    (onnxruntime + tokenizers, no torch/transformers) for 512 MB free
    tiers. Default "torch" keeps the local benchmark path unchanged."""
    return os.getenv("EMBEDDING_BACKEND", "torch").strip().lower()


def _get_onnx_session():
    """Lazy loader for int8-quantized SapBERT ONNX model + tokenizer.

    SAPBERT_ONNX_DIR must contain model_quantized.onnx and tokenizer.json
    (baked into the slim Docker image at build time, never committed).
    Fails closed with a clear error if absent.
    """
    global _ONNX_SESSION, _ONNX_TOKENIZER
    if _ONNX_SESSION is None:
        model_dir = Path(os.getenv("SAPBERT_ONNX_DIR", "/opt/sapbert-onnx"))
        model_path = model_dir / "model_quantized.onnx"
        tokenizer_path = model_dir / "tokenizer.json"
        if not model_path.is_file() or not tokenizer_path.is_file():
            raise FileNotFoundError(
                f"SapBERT ONNX artifacts missing in {model_dir} "
                "(expected model_quantized.onnx and tokenizer.json)"
            )
        import onnxruntime as ort
        from tokenizers import Tokenizer

        options = ort.SessionOptions()
        options.intra_op_num_threads = int(os.getenv("SAPBERT_ONNX_THREADS", "1"))
        options.inter_op_num_threads = 1
        _ONNX_SESSION = ort.InferenceSession(
            str(model_path), sess_options=options, providers=["CPUExecutionProvider"]
        )
        _ONNX_TOKENIZER = Tokenizer.from_file(str(tokenizer_path))
    return _ONNX_SESSION, _ONNX_TOKENIZER


def embed_texts(texts: List[str], max_length: int = 512) -> List[List[float]]:
    """L2-normalized 768-d SapBERT [CLS] embeddings for a batch of texts.

    Single entry point for both backends so retrieval and judge span
    search share identical semantics (CLS pooling, truncation, norm).
    """
    if not texts:
        return []
    import numpy as np

    if embedding_backend() == "onnx":
        session, tokenizer = _get_onnx_session()
        tokenizer.enable_truncation(max_length=max_length)
        tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")
        encodings = tokenizer.encode_batch(texts)
        input_ids = np.array([e.ids for e in encodings], dtype=np.int64)
        attention_mask = np.array([e.attention_mask for e in encodings], dtype=np.int64)
        token_type_ids = np.array([e.type_ids for e in encodings], dtype=np.int64)
        outputs = session.run(
            None,
            {
                "input_ids": input_ids,
                "attention_mask": attention_mask,
                "token_type_ids": token_type_ids,
            },
        )
        cls_rep = outputs[0][:, 0, :].astype(np.float32)
    else:
        import torch

        tokenizer, model, device = _get_sapbert_model()
        inputs = tokenizer(
            texts,
            padding=True,
            truncation=True,
            max_length=max_length,
            return_tensors="pt",
        ).to(device)
        with torch.no_grad():
            outputs = model(**inputs)
            cls_rep = outputs.last_hidden_state[:, 0, :].cpu().numpy().astype(np.float32)

    norms = np.linalg.norm(cls_rep, axis=1, keepdims=True)
    normalized = cls_rep / np.clip(norms, 1e-12, None)
    return normalized.tolist()


def _load_vector_store():
    """Loads pre-computed dense embeddings from persistent NPZ store if available."""
    global _STORE_LOADED, _STORE_MATRIX, _STORE_LOOKUP
    if not _STORE_LOADED:
        import numpy as np
        store_path = Path(__file__).resolve().parent.parent / "data" / "embeddings" / "policy_chunks_sapbert.npz"
        if store_path.exists():
            try:
                data = np.load(store_path)
                _STORE_MATRIX = data["embeddings"]  # Shape: (204, 768), float32
                chunk_ids = data["chunk_ids"]
                _STORE_LOOKUP = {str(cid): idx for idx, cid in enumerate(chunk_ids)}
            except (OSError, ValueError, KeyError):
                _STORE_MATRIX = None
                _STORE_LOOKUP = {}
        _STORE_LOADED = True
    return _STORE_MATRIX, _STORE_LOOKUP

class BM25Retriever:
    """
    In-memory BM25 Okapi lexical retriever for Medicare policy documents.
    Formula: IDF(q) * ((f(q, D) * (k1 + 1)) / (f(q, D) + k1 * (1 - b + b * (|D| / avgdl))))
    """
    def __init__(self, k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.corpus: List[Dict[str, Any]] = []
        self.doc_lengths: List[int] = []
        self.avg_doc_len: float = 0.0
        self.doc_freqs: Dict[str, int] = {}
        self.idf: Dict[str, float] = {}

    def _tokenize(self, text: str) -> List[str]:
        return [w for w in re.findall(r'\b[a-z0-9_]{2,}\b', text.lower()) if not w.isdigit()]

    def index_documents(self, documents: List[Dict[str, Any]]):
        self.corpus = documents
        self.doc_lengths = []
        self.doc_freqs = {}
        n_docs = len(documents)

        for doc in documents:
            tokens = self._tokenize(doc["content"])
            self.doc_lengths.append(len(tokens))
            unique_tokens = set(tokens)
            for t in unique_tokens:
                self.doc_freqs[t] = self.doc_freqs.get(t, 0) + 1

        self.avg_doc_len = (sum(self.doc_lengths) / n_docs) if n_docs > 0 else 0.0

        # Calculate BM25 IDF
        for token, df in self.doc_freqs.items():
            self.idf[token] = math.log(1.0 + (n_docs - df + 0.5) / (df + 0.5))

    def search(self, query: str, top_k: int = 5) -> List[Tuple[Dict[str, Any], float]]:
        query_tokens = self._tokenize(query)
        if not query_tokens or not self.corpus:
            return []

        scores: List[float] = [0.0] * len(self.corpus)

        for q in query_tokens:
            idf_val = self.idf.get(q, 0.0)
            if idf_val <= 0:
                continue

            for idx, doc in enumerate(self.corpus):
                tokens = self._tokenize(doc["content"])
                tf = tokens.count(q)
                if tf == 0:
                    continue
                d_len = self.doc_lengths[idx]
                denom = tf + self.k1 * (1.0 - self.b + self.b * (d_len / self.avg_doc_len))
                term_score = idf_val * ((tf * (self.k1 + 1.0)) / denom)
                scores[idx] += term_score

        ranked = sorted(zip(self.corpus, scores), key=lambda x: x[1], reverse=True)
        return [(doc, score) for doc, score in ranked[:top_k] if score > 0]


class DenseSemanticRetriever:
    """
    Semantic dense retriever with medical ontology concept projection.
    Provides cosine-similarity ranking over clinical embedding representations.
    """
    # Key clinical concept vocabulary vectors covering all 50 CMS policy domains
    CLINICAL_CONCEPT_VOCAB = [
        # 1. Core Cardiology & Sleep
        "lvef", "ejection_fraction", "systolic_heart_failure", "heart_failure", "cardiomyopathy",
        "nyha", "nyha_functional_class", "guideline_directed_medical_therapy", "gdmt",
        "implantable_cardioverter_defibrillator", "icd", "defibrillator",
        "myocardial_infarction", "post_myocardial_infarction", "waiting_period", "cardiogenic_shock",
        "obstructive_sleep_apnea", "sleep_apnea", "apnea_hypopnea_index", "ahi", "cpap", "bipap", "polysomnography",
        "aortic_stenosis", "tavr", "teer", "mitraclip", "heart_team_consensus",
        "atrial_fibrillation", "watchman", "left_atrial_appendage_closure",
        "diabetic_foot_ulcer", "hyperbaric_oxygen_therapy", "wagner_grade_3", "conservative_wound_care",
        # 2. Cardiovascular Interventions & Diagnostics
        "cardiac_rehab", "cardiac_rehabilitation", "coronary_artery_disease", "coronary_cta", "ccta",
        "myocardial_perfusion", "myocardial_perfusion_imaging", "pet_myocardial", "pacemaker", "cardiac_pacemaker",
        "bradycardia", "atrioventricular_block", "percutaneous_coronary_intervention", "pci", "stent", "angioplasty",
        "endovascular_aneurysm_repair", "evar", "abdominal_aortic_aneurysm", "peripheral_artery_disease", "atherectomy",
        "vein_ablation", "endovenous_radiofrequency", "great_saphenous_vein", "venous_insufficiency",
        # 3. Ophthalmology & Oculoplastic
        "cataract", "cataract_extraction", "phacoemulsification", "visual_acuity", "snellen", "glare_disability",
        "posterior_capsular_opacification", "blepharoplasty", "blepharoptosis", "mrd1", "marginal_reflex_distance",
        "superior_visual_field_restriction", "pseudoptosis", "brow_lift",
        # 4. Orthopedics (Joint & Extremity)
        "total_knee_arthroplasty", "knee_arthroplasty", "knee_osteoarthritis", "total_hip_arthroplasty", "hip_arthroplasty",
        "hip_osteoarthritis", "shoulder_arthroplasty", "reverse_shoulder_arthroplasty", "rotator_cuff", "rotator_cuff_tear",
        "supraspinatus_tear", "hip_arthroscopy", "femoroacetabular_impingement", "fai", "labral_tear", "cam_lesion",
        "knee_orthosis", "oa_knee_brace", "knee_brace", "hallux_valgus", "bunionectomy", "intermetatarsal_angle", "chondrocyte_implantation", "aci",
        "meniscus", "meniscal", "meniscectomy", "meniscal_tear", "knee_arthroscopy",
        # 5. Spine & Interventional Pain
        "anterior_cervical_discectomy_and_fusion", "acdf", "cervical_radiculopathy", "cervical_myelopathy",
        "lumbar_decompression", "lumbar_laminectomy", "lumbar_spinal_stenosis", "lumbar_fusion", "spondylolisthesis",
        "cervical_artificial_disc", "cervical_disc_arthroplasty", "sacroiliac_joint_fusion", "si_joint_fusion",
        "kyphoplasty", "vertebroplasty", "vertebral_compression_fracture", "epidural_steroid_injection", "esi",
        "lumbar_radiculopathy", "facet_joint_injection", "facet_medial_branch_block", "radiofrequency_ablation",
        # 6. Radiation Oncology & Oncology
        "intensity_modulated_radiation_therapy", "imrt", "stereotactic_body_radiation_therapy", "sbrt", "stereotactic_radiosurgery",
        "proton_beam_therapy", "proton_therapy", "oncology_pet", "fdg_pet", "pet_ct", "metabolic_tumor_volume",
        # 7. Radiology & Diagnostics
        "ct_chest", "chest_computed_tomography", "mri_brain", "brain_magnetic_resonance", "mri_lumbar_spine", "lumbar_mri",
        # 8. Neuromodulation, Pain Pumps & DMEPOS
        "spinal_cord_stimulation", "scs", "dorsal_column_stimulation", "trial_stimulation", "intrathecal_pump",
        "infusion_pump", "intrathecal_baclofen", "power_wheelchair", "power_mobility_device", "respiratory_assist_device",
        "noninvasive_ventilation", "bipap_st", "speech_generating_device", "augmentative_communication", "negative_pressure_wound_therapy",
        "wound_vac", "npwt",
        # 9. OPD Procedures & Plastic/Reconstructive
        "botulinum_toxin", "botox_injection", "cervical_dystonia", "chronic_migraine", "panniculectomy", "abdominal_pannus",
        "intertrigo", "rhinoplasty", "nasal_airway_obstruction", "septoplasty", "nasal_valve_collapse"
    ]

    def __init__(self, use_legacy_projection: bool = False):
        self.use_legacy_projection = use_legacy_projection
        if not use_legacy_projection:
            _load_vector_store()

    def _embed_text(self, text: str) -> List[float]:
        """
        Generates dense embedding representation.
        In default mode, extracts 768-dimensional L2-normalized SapBERT embeddings offline.
        When use_legacy_projection=True, computes hand-curated clinical concept vector.
        """
        if self.use_legacy_projection:
            lowered = text.lower()
            vec = []
            for concept in self.CLINICAL_CONCEPT_VOCAB:
                parts = concept.split("_")
                phrase = " ".join(parts)
                hyphenated = "-".join(parts)
                if concept in lowered or phrase in lowered or hyphenated in lowered:
                    vec.append(2.0)
                elif len(parts) > 1 and all(p in lowered for p in parts):
                    vec.append(1.5)
                else:
                    vec.append(0.0)

            norm = math.sqrt(sum(x * x for x in vec))
            if norm > 0:
                return [x / norm for x in vec]
            return [0.0] * len(vec)

        if not text or not text.strip():
            return [0.0] * 768

        return embed_texts([text], max_length=512)[0]

    def _cosine_similarity(self, v1: List[float], v2: List[float]) -> float:
        """
        Computes cosine similarity between two normalized vectors.
        Since vectors are L2-normalized, cosine similarity is their dot product.
        """
        dot = sum(a * b for a, b in zip(v1, v2))
        return max(0.0, min(1.0, float(dot)))

    def search(self, query: str, documents: List[Dict[str, Any]], top_k: int = 5) -> List[Tuple[Dict[str, Any], float]]:
        """
        Ranks documents against query using cosine similarity over SapBERT embeddings.
        Leverages pre-computed chunk embeddings from the persistent local vector store.
        """
        if not query or not query.strip() or not documents:
            return []

        if self.use_legacy_projection:
            q_vec = self._embed_text(query)
            scored = []
            for doc in documents:
                doc_vec = self._embed_text(doc.get("content", ""))
                sim = self._cosine_similarity(q_vec, doc_vec)
                if sim > 0:
                    scored.append((doc, sim))
            scored.sort(key=lambda x: x[1], reverse=True)
            return scored[:top_k]

        q_vec = self._embed_text(query)
        store_matrix, store_lookup = _load_vector_store()

        scored = []
        import numpy as np
        q_arr = np.array(q_vec, dtype=np.float32)

        for doc in documents:
            chunk_id = f"{doc.get('policy_id', '')}::{doc.get('section', '')}"
            if store_matrix is not None and chunk_id in store_lookup:
                idx = store_lookup[chunk_id]
                doc_vec = store_matrix[idx]
                sim = float(np.dot(q_arr, doc_vec))
            else:
                doc_vec = self._embed_text(doc.get("content", ""))
                sim = self._cosine_similarity(q_vec, doc_vec)

            sim_clamped = max(0.0, min(1.0, sim))
            # Semantic relevance floor: Settled empirical finding (v55-fix / v56).
            # v55 measurement proved identical 69/82/82 top-1/top-3/top-5 accuracy with or without floor.
            # The 0.50 floor is retained because it reliably filters background off-topic corpus noise
            # (< 0.50) without degrading recall or retrieval accuracy on clinical test vignettes.
            min_floor = 0.50 if len(documents) >= 50 else 0.0
            if sim_clamped > min_floor:
                scored.append((doc, float(sim_clamped)))

        scored.sort(key=lambda x: x[1], reverse=True)
        return scored[:top_k]


class HybridPolicyRetriever:
    """
    Enterprise Hybrid Lexical-Semantic Retriever:
    1. Chunks CMS policies into structured sections (Indications, Limitations, Exclusions, Billing).
    2. Runs BM25 Okapi for precise keyword/code matching.
    3. Runs Dense Semantic Retrieval for clinical intent.
    4. Merges candidate lists using Reciprocal Rank Fusion (RRF).
    """

    def __init__(self, db: Optional[Session] = None, use_declarative_only: bool = False):
        self.db = db
        self.use_declarative_only = use_declarative_only
        self.bm25 = BM25Retriever()
        self.dense = DenseSemanticRetriever(use_legacy_projection=use_declarative_only)
        self.chunks: List[Dict[str, Any]] = []
        self._build_index()

    def _build_index(self):
        policies = []
        if not self.use_declarative_only:
            if self.db:
                try:
                    policies = self.db.query(MedicarePolicy).all()
                except Exception:
                    policies = []

            if not policies:
                try:
                    from app.db.session import SessionLocal
                    with SessionLocal() as session:
                        policies = session.query(MedicarePolicy).all()
                except Exception:
                    policies = []

        chunks = []
        if policies:
            for p in policies:
                # Chunk 1: Policy Overview & Indications
                chunks.append({
                    "policy_id": p.policy_id,
                    "policy_title": p.title,
                    "section": "Indications & Coverage Summary",
                    "content": f"{p.policy_id} {p.title} {p.category} {p.description or ''}"
                })

                # Chunk 2: Statutory Criteria & Requirements
                for c in p.criteria:
                    chunks.append({
                        "policy_id": p.policy_id,
                        "policy_title": p.title,
                        "section": f"Criterion: {c.criterion_code}",
                        "criterion_code": c.criterion_code,
                        "is_exclusion": c.is_exclusion,
                        "content": f"{c.criterion_code} {c.name} {c.description} Keywords: {c.keywords} Waiting Period: {c.required_temporal_window}"
                    })
        else:
            # Resilient fallback: loads all 50 declarative policies from disk when database is empty
            try:
                from app.services.declarative_engine import DeclarativePolicyEngine
                declarative_policies = DeclarativePolicyEngine.get_all_policies()
                for p in declarative_policies:
                    chunks.append({
                        "policy_id": p.policy_id,
                        "policy_title": p.title,
                        "section": "Indications & Coverage Summary",
                        "content": f"{p.policy_id} {p.title} {p.category} {p.description or ''}"
                    })
                    for c in p.criteria:
                        chunks.append({
                            "policy_id": p.policy_id,
                            "policy_title": p.title,
                            "section": f"Criterion: {c.criterion_code}",
                            "criterion_code": c.criterion_code,
                            "is_exclusion": c.is_exclusion,
                            "content": f"{c.criterion_code} {c.name} {c.description} Keywords: {c.keywords} Waiting Period: {c.required_temporal_window}"
                        })
            except Exception:
                chunks = []

        self.chunks = chunks
        self.bm25.index_documents(chunks)

    def retrieve_hybrid(self, clinical_query: str, top_k: int = 5) -> List[Dict[str, Any]]:
        """
        Executes Reciprocal Rank Fusion (RRF) over BM25 and Dense Semantic results.
        RRF Score: sum( 1 / (k + rank) )
        """
        if not self.chunks:
            return []

        bm25_results = self.bm25.search(clinical_query, top_k=top_k * 2)
        dense_results = self.dense.search(clinical_query, self.chunks, top_k=top_k * 2)

        rrf_scores: Dict[str, float] = {}
        chunk_map: Dict[str, Dict[str, Any]] = {}
        c_param = 60.0

        # RRF from BM25
        for rank, (doc, score) in enumerate(bm25_results, 1):
            key = f"{doc['policy_id']}_{doc['section']}"
            chunk_map[key] = doc
            rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (c_param + rank))

        # RRF from Dense Semantic
        for rank, (doc, score) in enumerate(dense_results, 1):
            key = f"{doc['policy_id']}_{doc['section']}"
            chunk_map[key] = doc
            rrf_scores[key] = rrf_scores.get(key, 0.0) + (1.0 / (c_param + rank))

        # Rank aggregate policy candidates
        sorted_keys = sorted(rrf_scores.keys(), key=lambda k: rrf_scores[k], reverse=True)
        results = []
        seen_policies = set()

        for k in sorted_keys:
            doc = chunk_map[k]
            pid = doc["policy_id"]
            if pid not in seen_policies:
                seen_policies.add(pid)
                results.append({
                    "policy_id": pid,
                    "title": doc["policy_title"],
                    "top_matched_section": doc["section"],
                    "rrf_score": round(rrf_scores[k], 4),
                    "hybrid_score": round(rrf_scores[k], 4),
                    "matched_content": doc["content"][:200] + "..."
                })
            if len(results) >= top_k:
                break

        return results

    def retrieve_grounded_chunks(
        self,
        clinical_query: str,
        policy_id: Optional[str] = None,
        top_k: int = 5,
        fail_closed: bool = True,
    ) -> Dict[str, Any]:
        """
        Grounded RAG retrieval path (Steps 1-2):
        1. Validates persisted SapBERT vector store deterministically (fail-closed if invalid/stale).
        2. Embeds query locally with offline SapBERT (fail-closed if model unavailable).
        3. Runs BM25 + vector-store cosine search -> RRF -> criteria-coverage rerank -> top-N chunks
           with chunk_id, policy_id, section, and score provenance.
        """
        if not clinical_query or not clinical_query.strip():
            return {
                "status": "FAIL_CLOSED",
                "reason": "Empty clinical query.",
                "store_validation": None,
                "chunks": [],
            }
        if not self.chunks:
            return {
                "status": "FAIL_CLOSED",
                "reason": "No policy chunks indexed.",
                "store_validation": None,
                "chunks": [],
            }

        store_validation = None
        if not self.use_declarative_only:
            store_validation = validate_vector_store(expected_chunks=self.chunks)
            if not store_validation["valid"] and fail_closed:
                return {
                    "status": "FAIL_CLOSED",
                    "reason": "; ".join(store_validation["errors"]) or store_validation["status"],
                    "store_validation": store_validation,
                    "chunks": [],
                }

        candidate_chunks = self.chunks
        if policy_id:
            scoped = [c for c in self.chunks if c.get("policy_id") == policy_id]
            if scoped:
                candidate_chunks = scoped

        bm25_scores: Dict[str, float] = {}
        for doc, score in self.bm25.search(clinical_query, top_k=len(self.chunks)):
            cid = f"{doc['policy_id']}::{doc['section']}"
            bm25_scores[cid] = float(score)

        try:
            dense_results = self.dense.search(clinical_query, candidate_chunks, top_k=len(candidate_chunks))
        except Exception as exc:
            if fail_closed:
                return {
                    "status": "FAIL_CLOSED",
                    "reason": f"Local SapBERT embedding unavailable: {exc}",
                    "store_validation": store_validation,
                    "chunks": [],
                }
            dense_results = []

        dense_scores: Dict[str, float] = {}
        for doc, score in dense_results:
            cid = f"{doc['policy_id']}::{doc['section']}"
            dense_scores[cid] = float(score)

        # RRF over candidate_chunks
        bm25_ranked = sorted(
            [c for c in candidate_chunks if bm25_scores.get(f"{c['policy_id']}::{c['section']}", 0.0) > 0.0],
            key=lambda c: bm25_scores.get(f"{c['policy_id']}::{c['section']}", 0.0),
            reverse=True,
        )
        dense_ranked = sorted(
            [c for c in candidate_chunks if dense_scores.get(f"{c['policy_id']}::{c['section']}", 0.0) > 0.0],
            key=lambda c: dense_scores.get(f"{c['policy_id']}::{c['section']}", 0.0),
            reverse=True,
        )

        rrf_scores: Dict[str, float] = {}
        c_param = 60.0
        for rank, doc in enumerate(bm25_ranked, 1):
            cid = f"{doc['policy_id']}::{doc['section']}"
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (c_param + rank))
        for rank, doc in enumerate(dense_ranked, 1):
            cid = f"{doc['policy_id']}::{doc['section']}"
            rrf_scores[cid] = rrf_scores.get(cid, 0.0) + (1.0 / (c_param + rank))

        query_tokens = set(self.bm25._tokenize(clinical_query))
        chunk_by_id = {f"{c['policy_id']}::{c['section']}": c for c in candidate_chunks}

        scored_chunks = []
        for cid, doc in chunk_by_id.items():
            base_rrf = rrf_scores.get(cid, 0.0)
            doc_tokens = set(self.bm25._tokenize(doc.get("content", "")))
            overlap_ratio = (len(query_tokens & doc_tokens) / max(len(doc_tokens), 1)) if doc_tokens else 0.0
            is_criterion_chunk = 1.0 if doc.get("criterion_code") else 0.0
            rerank_score = round(base_rrf + 0.002 * overlap_ratio + 0.001 * is_criterion_chunk, 6)
            scored_chunks.append({
                "chunk_id": cid,
                "policy_id": doc["policy_id"],
                "policy_title": doc.get("policy_title", ""),
                "section": doc["section"],
                "criterion_code": doc.get("criterion_code"),
                "bm25_score": round(bm25_scores.get(cid, 0.0), 4),
                "dense_score": round(dense_scores.get(cid, 0.0), 4),
                "rrf_score": round(base_rrf, 6),
                "rerank_score": rerank_score,
                "content": doc["content"],
            })

        scored_chunks.sort(key=lambda x: (x["rerank_score"], x["dense_score"], x["bm25_score"]), reverse=True)
        return {
            "status": "OK",
            "reason": None,
            "store_validation": store_validation,
            "chunks": scored_chunks[:top_k],
        }

