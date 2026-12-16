"""Train Tollgate's own question network (tollgate/neural) on SQuAD 1.1 and write tollgate/neural/weights.json.

    curl -O https://rajpurkar.github.io/SQuAD-explorer/dataset/train-v1.1.json   # 30 MB
    curl -O https://rajpurkar.github.io/SQuAD-explorer/dataset/dev-v1.1.json     # 5 MB
    .venv/bin/python scripts/train_neural.py train-v1.1.json dev-v1.1.json

Needs numpy (only here: the app runs the network without it). Takes a few minutes on a CPU.
Delete the SQuAD files afterwards: the app does not need them.

What is learned: in SQuAD people read a Wikipedia paragraph and wrote questions, marking the answer in the text.
For every question the network sees all candidate phrases of the answer's sentence and learns to rank the one the
person chose first (a softmax over the sentence's candidates), and, from the question's wording, which kind of
answer it is (thing / person / time / place / number).
"""

from __future__ import annotations

import json
import random
import re
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from tollgate.neural.text import FEATURES, TYPES, Document, candidates, question_type, stop, tokens  # noqa: E402

OUT = Path(__file__).resolve().parents[1] / "tollgate" / "neural" / "weights.json"
MAX_GROUP = 48          # candidates per sentence (the answer plus a random sample of the rest)
HIDDEN = (32, 16)
SEED = 7

_SPLIT = re.compile(r"(?<=[.!?])\s+(?=[\"“(\[]?[A-Z0-9])")


def sentences(text: str) -> list[tuple[int, int]]:
    bounds, start = [], 0
    for m in _SPLIT.finditer(text):
        bounds.append((start, m.start()))
        start = m.end()
    bounds.append((start, len(text)))
    return [(a, b) for a, b in bounds if b > a]


def groups(path: str, rng: random.Random, limit: int | None = None):
    """(features of a sentence's candidates, index of the answer, answer type) for every usable question."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))["data"]
    X, pos, kinds, found, total = [], [], [], 0, 0
    heuristic_hits = 0
    for article in data:
        title = article["title"].replace("_", " ")
        for paragraph in article["paragraphs"]:
            context = paragraph["context"]
            bounds = sentences(context)
            toks = [tokens(context[a:b]) for a, b in bounds]
            doc = Document([[t for t, _, _ in s] for s in toks], title)
            cache: dict[int, tuple[list[tuple[int, int]], list[list[float]]]] = {}
            for qa in paragraph["qas"]:
                total += 1
                answer = qa["answers"][0]
                a0 = answer["answer_start"]
                a1 = a0 + len(answer["text"])
                s = next((k for k, (a, b) in enumerate(bounds) if a <= a0 < b), None)
                if s is None or a1 > bounds[s][1]:
                    continue
                base = bounds[s][0]
                inside = [k for k, (_, st, en) in enumerate(toks[s]) if st + base < a1 and en + base > a0]
                words = [k for k in inside if toks[s][k][0][:1].isalnum() and not stop(toks[s][k][0])]
                if not words:
                    continue
                i, j = words[0], words[-1]
                if s not in cache:
                    spans = candidates(doc.sentences[s])
                    cache[s] = (spans, [doc.features(s, a, b) for a, b in spans])
                spans, feats = cache[s]
                if (i, j) not in spans:
                    continue            # longer than 4 words, or broken by punctuation
                found += 1
                gold = spans.index((i, j))
                others = [k for k in range(len(spans)) if k != gold]
                if len(others) >= MAX_GROUP:
                    others = rng.sample(others, MAX_GROUP - 1)
                order = [gold] + others
                rng.shuffle(order)
                X.append([feats[k] for k in order])
                pos.append(order.index(gold))
                kinds.append(question_type(qa["question"]))
                heuristic_hits += _old_pick(doc, s, spans) == gold
                if limit and found >= limit:
                    return X, pos, kinds, found, total, heuristic_hits
    return X, pos, kinds, found, total, heuristic_hits


def _old_pick(doc: Document, s: int, spans: list[tuple[int, int]]) -> int:
    """The built-in generator's choice before the network: the longest word that recurs in the material."""
    toks = doc.sentences[s]
    best, key = -1, None
    for k, (i, j) in enumerate(spans):
        if i != j or len(toks[i]) < 5:
            continue
        w = toks[i]
        candidate = (min(doc.freq.get(w.casefold(), 1), 4), len(w))
        if key is None or candidate > key:
            best, key = k, candidate
    return best


def pad(X, pos):
    G = max(len(g) for g in X)
    F = len(FEATURES)
    A = np.zeros((len(X), G, F), dtype=np.float32)
    M = np.zeros((len(X), G), dtype=bool)
    for n, g in enumerate(X):
        A[n, :len(g)] = g
        M[n, :len(g)] = True
    return A, M, np.asarray(pos)


def init(rng: np.random.Generator, sizes):
    return [(rng.normal(0, np.sqrt(2.0 / a), (a, b)).astype(np.float32), np.zeros(b, dtype=np.float32))
            for a, b in zip(sizes[:-1], sizes[1:])]


def forward(params, R):
    hs = [R]
    h = R
    for k, (W, b) in enumerate(params):
        h = h @ W + b
        if k < len(params) - 1:
            h = np.maximum(h, 0.0)
        hs.append(h)
    return hs


def step(params, A, M, P, T, type_weight=0.5):
    B, G, F = A.shape
    R = A.reshape(B * G, F)
    hs = forward(params, R)
    out = hs[-1].reshape(B, G, -1)
    score = np.where(M, out[:, :, 0], -1e9)
    score = score - score.max(axis=1, keepdims=True)
    p = np.exp(score) * M
    p /= p.sum(axis=1, keepdims=True)
    rows = np.arange(B)
    span_loss = -np.log(p[rows, P] + 1e-12).mean()
    d_out = np.zeros_like(out)
    d_score = p.copy()
    d_score[rows, P] -= 1.0
    d_out[:, :, 0] = d_score / B
    logits = out[rows, P, 1:]
    logits = logits - logits.max(axis=1, keepdims=True)
    q = np.exp(logits)
    q /= q.sum(axis=1, keepdims=True)
    type_loss = -np.log(q[rows, T] + 1e-12).mean()
    d_type = q.copy()
    d_type[rows, T] -= 1.0
    d_out[rows, P, 1:] = type_weight * d_type / B
    grads = []
    d = d_out.reshape(B * G, -1)
    for k in range(len(params) - 1, -1, -1):
        W, _ = params[k]
        grads.append((hs[k].T @ d, d.sum(axis=0)))
        if k:
            d = (d @ W.T) * (hs[k] > 0)
    return span_loss, type_loss, grads[::-1]


def evaluate(params, A, M, P, T):
    B, G, F = A.shape
    out = forward(params, A.reshape(B * G, F))[-1].reshape(B, G, -1)
    score = np.where(M, out[:, :, 0], -1e9)
    rank = (score > score[np.arange(B), P][:, None]).sum(axis=1)
    types = out[np.arange(B), P, 1:].argmax(axis=1)
    return {"top1": float((rank == 0).mean()), "top3": float((rank < 3).mean()),
            "mrr": float((1.0 / (rank + 1)).mean()), "type": float((types == T).mean()),
            "random_top1": float((1.0 / M.sum(axis=1)).mean())}


def main(train_path: str, dev_path: str) -> None:
    rng = random.Random(SEED)
    t0 = time.time()
    X, pos, kinds, found, total, _ = groups(train_path, rng)
    print(f"train: {found} of {total} questions have a 1-4 word answer among the candidates ({time.time() - t0:.0f} s)")
    Xd, posd, kindsd, foundd, totald, old_hits = groups(dev_path, rng)
    print(f"dev: {foundd} of {totald}")

    flat = np.asarray([row for g in X for row in g], dtype=np.float32)
    mean, std = flat.mean(axis=0), flat.std(axis=0) + 1e-4
    del flat

    def prepared(X, pos, kinds):
        A, M, P = pad(X, pos)
        return (A - mean) / std * M[:, :, None], M, P, np.asarray(kinds)

    A, M, P, T = prepared(X, pos, kinds)
    Ad, Md, Pd, Td = prepared(Xd, posd, kindsd)
    print("type shares (train):", {TYPES[k]: round(float((T == k).mean()), 3) for k in range(len(TYPES))})

    nrng = np.random.default_rng(SEED)
    params = init(nrng, [len(FEATURES), *HIDDEN, 1 + len(TYPES)])
    m = [(np.zeros_like(W), np.zeros_like(b)) for W, b in params]
    v = [(np.zeros_like(W), np.zeros_like(b)) for W, b in params]
    lr, beta1, beta2, t = 3e-3, 0.9, 0.999, 0
    batch = 256
    best, best_params = -1.0, None
    for epoch in range(12):
        order = nrng.permutation(len(P))
        losses = []
        for start in range(0, len(order), batch):
            idx = order[start:start + batch]
            sl, tl, grads = step(params, A[idx], M[idx], P[idx], T[idx])
            losses.append((sl, tl))
            t += 1
            for k, ((W, b), (gW, gb)) in enumerate(zip(params, grads)):
                for which, (p_, g_) in enumerate(((W, gW), (b, gb))):
                    m[k][which][...] = beta1 * m[k][which] + (1 - beta1) * g_
                    v[k][which][...] = beta2 * v[k][which] + (1 - beta2) * g_ * g_
                    mh = m[k][which] / (1 - beta1 ** t)
                    vh = v[k][which] / (1 - beta2 ** t)
                    p_ -= lr * mh / (np.sqrt(vh) + 1e-8)
        if epoch == 7:
            lr /= 3
        result = evaluate(params, Ad, Md, Pd, Td)
        sl, tl = np.mean(losses, axis=0)
        print(f"epoch {epoch + 1}: span loss {sl:.3f}, type loss {tl:.3f}, dev {result}")
        if result["mrr"] > best:
            best, best_params = result["mrr"], [(W.copy(), b.copy()) for W, b in params]
    result = evaluate(best_params, Ad, Md, Pd, Td)
    majority = float((Td == np.bincount(T).argmax()).mean())
    print(f"best dev: {result}; old built-in pick top1 {old_hits / foundd:.3f}; type majority {majority:.3f}")

    info = {"trained_on": "SQuAD 1.1 train", "examples": int(len(P)), "dev_examples": int(len(Pd)),
            "dev_top1": round(result["top1"], 3), "dev_top3": round(result["top3"], 3),
            "dev_type_accuracy": round(result["type"], 3), "random_top1": round(result["random_top1"], 3),
            "old_builtin_top1": round(old_hits / foundd, 3), "type_majority": round(majority, 3)}
    data = {"features": FEATURES, "types": TYPES, "info": info,
            "mean": [round(float(x), 5) for x in mean], "std": [round(float(x), 5) for x in std],
            "layers": [{"W": [[round(float(w), 5) for w in row] for row in W], "b": [round(float(x), 5) for x in b]}
                       for W, b in best_params]}
    OUT.write_text(json.dumps(data, separators=(",", ":")), encoding="utf-8")
    print(f"wrote {OUT} ({OUT.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], sys.argv[2])
