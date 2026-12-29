"""Локальный поиск по нормированным векторам MiniLM. Диск для кеша не используется."""

import hashlib
import threading
from collections import Counter
from functools import lru_cache

from finlab.context import clean, terms, with_matches
from tools.setup_search import ROOT

MODEL = ROOT / "model_quint8_avx2.onnx"
TOKENIZER = ROOT / "tokenizer.json"
LOCK = threading.Lock()


def available():
    return MODEL.is_file() and TOKENIZER.is_file()


@lru_cache(maxsize=1)
def encoder():
    import onnxruntime as rt
    from tokenizers import Tokenizer

    tokenizer = Tokenizer.from_file(str(TOKENIZER))
    tokenizer.enable_truncation(max_length=96)
    tokenizer.enable_padding(pad_id=1, pad_token="<pad>")
    config = rt.SessionOptions()
    config.intra_op_num_threads = 3
    model = rt.InferenceSession(str(MODEL), config, providers=["CPUExecutionProvider"])
    return tokenizer, model, {}


def embed(texts):
    import numpy as np

    tokenizer, model, cache = encoder()
    keys = [hashlib.sha256(text.encode()).digest() for text in texts]
    vectors = {key: cache[key] for key in keys if key in cache}
    missing = list(
        {k: t for k, t in zip(keys, texts, strict=True) if k not in vectors}.items()
    )
    for start in range(0, len(missing), 16):
        batch = missing[start : start + 16]
        tokens = tokenizer.encode_batch([text for _, text in batch])
        ids = np.asarray([t.ids for t in tokens], dtype=np.int64)
        mask = np.asarray([t.attention_mask for t in tokens], dtype=np.int64)
        states = model.run(
            None,
            {
                "input_ids": ids,
                "attention_mask": mask,
                "token_type_ids": np.zeros_like(ids),
            },
        )[0]
        pooled = (states * mask[:, :, None].astype(np.float32)).sum(axis=1)
        pooled /= np.maximum(np.linalg.norm(pooled, axis=1, keepdims=True), 1e-9)
        for (key, _), vec in zip(batch, pooled, strict=True):
            vectors[key] = vec
            if len(cache) >= 8192:
                cache.pop(next(iter(cache)))
            cache[key] = vec
    return np.stack([vectors[key] for key in keys])


def search(query, examples, row_id, active):
    """По одному лучшему совпадению на операцию. Комментарии остаются локальными."""
    query = clean(query).casefold()
    if not terms(query):
        return []
    documents = {}
    for rid, (description, _, note, category) in examples.items():
        if rid == row_id or category not in active:
            continue
        for text in (note, description):
            value = clean(text).casefold()
            if terms(value):
                documents.setdefault(value, []).append(rid)
    if not documents:
        return []
    with LOCK:
        matrix = embed([query, *documents])
        scores = matrix[1:] @ matrix[0]
    best = {}
    for ids, score in zip(documents.values(), scores, strict=True):
        for rid in ids:
            best[rid] = max(best.get(rid, -1), float(score))
    ranked = sorted(best.items(), key=lambda pair: (-pair[1], pair[0]))
    return [
        (rid, score) for rid, score in ranked if score >= max(0.55, ranked[0][1] - 0.08)
    ]


def enrich(data, examples, results):
    if not results:
        return data
    matches = Counter()
    for rid, _ in results:
        description, group, _, category = examples[rid]
        matches[clean(description)[:64], clean(group)[:32], category] += 1
    return with_matches(data, matches, "смысл покупки")
