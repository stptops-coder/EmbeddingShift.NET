"""Recompute 20 optimizer steps using only Python's standard library. No network or model."""
import hashlib
import json
import math
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text(encoding="utf-8"))


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def layer(z, gamma, bias):
    h = [x * g + b for x, g, b in zip(z, gamma, bias)]
    length = math.sqrt(dot(h, h))
    return [x / length for x in h], length


def batch(z, gamma, bias, labels, scale):
    """Gradient of mean cross-entropy, including both sides of the cosine."""
    n_doc = 3
    if len(z) != n_doc + len(labels):
        raise ValueError("This step accepts only documents plus the training questions.")
    v, lengths = zip(*(layer(x, gamma, bias) for x in z))
    adj = [[0.0] * len(gamma) for _ in v]
    loss = 0.0
    for i, label in enumerate(labels, start=n_doc):
        logits = [scale * dot(v[i], v[j]) for j in range(n_doc)]
        exp = [math.exp(s - max(logits)) for s in logits]
        probs = [x / sum(exp) for x in exp]
        loss -= math.log(probs[label]) / len(labels)
        for j, p in enumerate(probs):
            coeff = scale * (p - int(j == label)) / len(labels)
            for k in range(len(gamma)):
                adj[i][k] += coeff * v[j][k]
                adj[j][k] += coeff * v[i][k]
    grad = [0.0] * len(gamma)
    for x, u, size, a in zip(z, v, lengths, adj):
        projection = dot(u, a)
        for k in range(len(gamma)):
            grad[k] += x[k] * (a[k] - u[k] * projection) / size
    return loss, grad


def score(z, gamma, bias):
    v = [layer(x, gamma, bias)[0] for x in z]
    return [[dot(q, d) for d in v[:3]] for q in v[3:]]


def winner(row):
    return max(range(len(row)), key=row.__getitem__)


def compute():
    data, features = read("cases"), read("reference/features")
    cfg, questions = data["config"], data["questions"]
    rows = data["documents"] + questions
    digest = hashlib.sha256("\n".join(r["text"] for r in rows).encode()).hexdigest()
    if [r["id"] for r in rows] != features["ids"] or digest != features["textHash"]:
        raise ValueError("Text or order changed. New texts require a full encoder pass.")
    z, bias, start = features["z"], features["bias"], features["start"]
    if len(z) != len(rows) or any(len(x) != 128 for x in z + [bias, start]):
        raise ValueError("Incorrect feature dimensions")
    ids = [i for i, q in enumerate(questions) if q["split"] == "train"]
    train_z = z[:3] + [z[i + 3] for i in ids]
    labels = [questions[i]["target"] for i in ids]
    gamma = start[:]
    history = []
    for step in range(cfg["steps"] + 1):
        loss, grad = batch(train_z, gamma, bias, labels, cfg["logit_scale"])
        history.append((loss, gamma, grad))
        if step < cfg["steps"]:
            gamma = [g - cfg["lr"] * d for g, d in zip(gamma, grad)]
    return questions, history, score(z, start, bias), score(z, gamma, bias)


def verify(history, start_scores, end_scores):
    # The reference file is read only after the final model is computed.
    ref = read("reference/run")
    if len(history) != len(ref["trace"]):
        raise ValueError("The training schedule differs from the reference run")
    def error(a, b):
        if len(a) != len(b):
            raise ValueError("Incompatible reference data")
        return max(abs(x - y) for x, y in zip(a, b))
    gap = error(history[0][2], ref["gradient"])
    for (loss, g, _), row in zip(history, ref["trace"]):
        gap = max(gap, abs(loss - row["loss"]), error(g, row["gamma"]))
    for scores, field in [(start_scores, "scoresBefore"), (end_scores, "scoresAfter")]:
        if len(scores) != len(ref[field]):
            raise ValueError("Question count differs")
        for a, b in zip(scores, ref[field]):
            gap = max(gap, error(a, b))
            if winner(a) != winner(b):
                raise ValueError("Top-1 mismatch")
    if not math.isfinite(gap) or gap > 0.00001:
        raise ValueError(f"Deviation from PyTorch too large: {gap}")
    return gap


def main():
    questions, history, before, after = compute()
    gap = verify(history, before, after)
    print("Inside / Mini-Insurance | 128 parameters, no model download")
    print("step    loss      gamma[10]")
    for n in (0, 1, 5, 10, 20):
        print(f"{n:4}    {history[n][0]:.6f}  {history[n][1][10]:.6f}")
    for split in ("train", "P", "N", "T"):
        ids = [i for i, q in enumerate(questions) if q["split"] == split]
        counts = [sum(winner(s[i]) == questions[i]["target"] for i in ids)
                  for s in (before, after)]
        print(f"{split:5}   top 1  {counts[0]}/{len(ids)} -> {counts[1]}/{len(ids)}")
    for q, a, b in zip(questions, before, after):
        if winner(a) != winner(b):
            print(q["id"], q["text"])
            for d, old, new in zip(read("cases")["documents"], a, b):
                print(f"  {d['id']:22} {old:.5f} -> {new:.5f}")
    print(f"OK. All top results reproduced. Maximum absolute error: {gap:.2g}")


if __name__ == "__main__":
    main()
