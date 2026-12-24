"""
Export SapBERT to int8-quantized ONNX for the slim (512 MB) hosted demo.

Build-time only: requires torch + transformers + onnx + onnxruntime.
NOTE: transformers v5 cannot trace this BERT model to ONNX
(masking_utils cache_position bug, verified Dec 24 2026); the slim
Docker builder therefore pins transformers==4.44.2 for export only.
Runtime uses onnxruntime + tokenizers, no torch/transformers.

Usage:
    python scripts/export_sapbert_onnx.py [output_dir]   # default /opt/sapbert-onnx
Writes model_quantized.onnx (~105 MB) and tokenizer.json. The fp32
intermediate is deleted. Artifacts are baked into the image, never committed.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

MODEL_NAME = "cambridgeltl/SapBERT-from-PubMedBERT-fulltext"


def export(output_dir: Path) -> None:
    import torch
    from onnxruntime.quantization import QuantType, quantize_dynamic
    from transformers import AutoModel, AutoTokenizer

    output_dir.mkdir(parents=True, exist_ok=True)
    local_only = os.getenv("HF_HUB_OFFLINE", "0") == "1"
    tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, local_files_only=local_only)
    model = AutoModel.from_pretrained(
        MODEL_NAME, local_files_only=local_only, attn_implementation="eager"
    ).eval()

    class Wrapper(torch.nn.Module):
        def __init__(self, inner):
            super().__init__()
            self.inner = inner

        def forward(self, input_ids, attention_mask, token_type_ids):
            return self.inner(
                input_ids=input_ids,
                attention_mask=attention_mask,
                token_type_ids=token_type_ids,
            ).last_hidden_state

    enc = tokenizer(["export sample sentence"], return_tensors="pt")
    args = (enc["input_ids"], enc["attention_mask"], enc["token_type_ids"])
    fp32_path = output_dir / "model.onnx"
    torch.onnx.export(
        Wrapper(model),
        args,
        str(fp32_path),
        input_names=["input_ids", "attention_mask", "token_type_ids"],
        output_names=["last_hidden_state"],
        dynamic_axes={
            **{k: {0: "batch", 1: "seq"} for k in ("input_ids", "attention_mask", "token_type_ids")},
            "last_hidden_state": {0: "batch", 1: "seq"},
        },
        opset_version=14,
        do_constant_folding=True,
        dynamo=False,
    )
    tokenizer.backend_tokenizer.save(str(output_dir / "tokenizer.json"))
    quantize_dynamic(
        str(fp32_path),
        str(output_dir / "model_quantized.onnx"),
        weight_type=QuantType.QInt8,
    )
    fp32_path.unlink(missing_ok=True)
    print(f"ONNX SapBERT written to {output_dir}")


if __name__ == "__main__":
    export(Path(sys.argv[1]) if len(sys.argv) > 1 else Path("/opt/sapbert-onnx"))
