"""ONNX slim SapBERT backend: dispatch, normalization, fail-closed."""

import numpy as np
import pytest

from app.services import hybrid_retriever as hr


def test_default_backend_is_torch(monkeypatch):
    monkeypatch.delenv("EMBEDDING_BACKEND", raising=False)
    assert hr.embedding_backend() == "torch"


def test_onnx_backend_selected_by_env(monkeypatch):
    monkeypatch.setenv("EMBEDDING_BACKEND", "ONNX")
    assert hr.embedding_backend() == "onnx"


def test_onnx_missing_artifacts_fail_closed(monkeypatch, tmp_path):
    monkeypatch.setattr(hr, "_ONNX_SESSION", None)
    monkeypatch.setattr(hr, "_ONNX_TOKENIZER", None)
    monkeypatch.setenv("SAPBERT_ONNX_DIR", str(tmp_path))
    with pytest.raises(FileNotFoundError, match="SapBERT ONNX artifacts missing"):
        hr._get_onnx_session()


def test_onnx_embed_texts_normalizes_cls(monkeypatch):
    class FakeEncoding:
        def __init__(self, ids):
            self.ids = ids
            self.attention_mask = [1] * len(ids)
            self.type_ids = [0] * len(ids)

    class FakeTokenizer:
        def enable_truncation(self, max_length):
            self.max_length = max_length

        def enable_padding(self, pad_id, pad_token):
            pass

        def encode_batch(self, texts):
            return [FakeEncoding([101, 2000 + i, 102]) for i, _ in enumerate(texts)]

    class FakeSession:
        def run(self, _outputs, feeds):
            batch = feeds["input_ids"].shape[0]
            seq = feeds["input_ids"].shape[1]
            out = np.zeros((batch, seq, 768), dtype=np.float32)
            out[:, 0, 0] = 3.0
            out[:, 0, 1] = 4.0
            return [out]

    monkeypatch.setenv("EMBEDDING_BACKEND", "onnx")
    monkeypatch.setattr(hr, "_get_onnx_session", lambda: (FakeSession(), FakeTokenizer()))
    vecs = hr.embed_texts(["a", "b"], max_length=256)
    assert len(vecs) == 2
    assert len(vecs[0]) == 768
    assert vecs[0][0] == pytest.approx(0.6)
    assert vecs[0][1] == pytest.approx(0.8)
    assert float(np.linalg.norm(vecs[0])) == pytest.approx(1.0)


def test_embed_texts_empty():
    assert hr.embed_texts([]) == []
