"""bge-small-en-v1.5 on onnxruntime: the same vectors as sentence-transformers, without torch."""

import base64
import logging
import os
from pathlib import Path

import numpy as np

log = logging.getLogger(__name__)

MODEL = "BAAI/bge-small-en-v1.5"
REVISION = "5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
DIM = 384
MAX_TOKENS = 512


def quantise(vectors: np.ndarray) -> np.ndarray:
    """Unit vectors to int8, scaled by 127. So dot(a, b) / 127**2 is about the cosine."""
    return np.clip(np.rint(np.asarray(vectors, dtype=np.float32) * 127), -127, 127).astype(np.int8)


def to_base64(vector: np.ndarray) -> str:
    if vector.shape != (DIM,) or vector.dtype != np.int8:
        raise ValueError(f"expected {DIM} int8 values, got {vector.dtype} {vector.shape}")
    return base64.b64encode(vector.tobytes()).decode("ascii")


def _file(name: str) -> str:
    from huggingface_hub import hf_hub_download

    # The revision is a fixed commit, so files already on disk are used without asking the server
    return hf_hub_download(MODEL, name, revision=REVISION, token=os.environ.get("HF_TOKEN") or None)


class Embedder:
    def __init__(self, folder: Path | None = None):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        model = str(folder / "onnx/model.onnx") if folder else _file("onnx/model.onnx")
        self._tokenizer = Tokenizer.from_file(
            str(folder / "tokenizer.json") if folder else _file("tokenizer.json")
        )
        self._tokenizer.enable_truncation(MAX_TOKENS)
        self._tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")  # noqa: S106
        options = ort.SessionOptions()
        options.log_severity_level = 3
        self._session = ort.InferenceSession(model, options, providers=["CPUExecutionProvider"])

    def __call__(self, texts: list[str], batch: int = 16) -> np.ndarray:
        """One unit vector per text."""
        out = np.zeros((len(texts), DIM), dtype=np.float32)
        order = sorted(range(len(texts)), key=lambda i: len(texts[i]))  # similar lengths, little padding
        for at in range(0, len(order), batch):
            rows = order[at : at + batch]
            coded = self._tokenizer.encode_batch([texts[i] for i in rows])
            ids = np.array([c.ids for c in coded], dtype=np.int64)
            hidden = self._session.run(
                ["last_hidden_state"],
                {
                    "input_ids": ids,
                    "attention_mask": np.array([c.attention_mask for c in coded], dtype=np.int64),
                    "token_type_ids": np.zeros_like(ids),
                },
            )[0]
            first = hidden[:, 0]  # this model uses the first token, not the mean
            out[rows] = first / np.linalg.norm(first, axis=1, keepdims=True)
        return out
