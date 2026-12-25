"""Train only the external query matrix. No encoder or network access."""
import argparse
import json
from pathlib import Path

import torch
import torch.nn.functional as F

from evaluation import evaluate, print_table

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
DTYPE = torch.float64
DIM = 128
SCALE, RATE, STEPS = 16.0, 0.01, 20
TRAIN_IDS = ["q1", "q2", "q3", "q4", "q5"]
Q4 = TRAIN_IDS.index("q4")
DOC_IDS = ["policy-fire-water", "policy-flood-storm", "policy-theft-claims"]


def vectors(rows):
    x = torch.tensor([r["vector"] for r in rows], dtype=DTYPE)
    if x.shape != (len(rows), DIM) or not torch.isfinite(x).all():
        raise ValueError("Expected finite 128-dimensional embeddings")
    if (x.norm(dim=1) - 1).abs().max() > 1e-10:
        raise ValueError("Expected unit vectors")
    return x


def training_inputs(folder):
    data = json.loads((folder / "train.json").read_text(encoding="utf-8"))
    docs, rows = data["documents"], data["questions"]
    if [r["id"] for r in docs] != DOC_IDS:
        raise ValueError("Unexpected policy order")
    if [r["id"] for r in rows] != TRAIN_IDS or any(r["split"] != "train" for r in rows):
        raise ValueError("Training must contain only q1 to q5, in order")
    labels = torch.tensor([DOC_IDS.index(r["target"]) for r in rows])
    return rows, vectors(rows), vectors(docs), labels


def similarities(W, Q, D):
    # Each row holds one question. Q @ W.T represents W @ q for each column vector q.
    shifted = F.normalize(Q @ W.T, dim=1)
    return shifted @ D.T  # D is already normalized and remains constant


def probe_q4(Q, D, labels):
    """Diagnostic at identity. This temporary W never enters training."""
    W = torch.eye(DIM, dtype=DTYPE, requires_grad=True)
    q, target = Q[Q4:Q4 + 1], labels[Q4:Q4 + 1]
    scores = similarities(W, q, D)
    loss = F.cross_entropy(SCALE * scores, target)
    loss.backward()
    gradient = W.grad[0, 0].item()
    points = []
    with torch.no_grad():
        for value in (0.99, 1.0, 1.01):
            probe = W.clone()
            probe[0, 0] = value
            s = similarities(probe, q, D)
            points.append(dict(w=value, loss=F.cross_entropy(SCALE * s, target).item(),
                               scores=s[0].tolist()))
    return dict(points=points, gradient=gradient, share=(-loss.detach()).exp().item())


def fit(Q, D, labels):
    """Full-batch SGD. Only W is a parameter. No access to evaluation data."""
    W = torch.eye(DIM, dtype=DTYPE, requires_grad=True)
    optimizer = torch.optim.SGD([W], lr=RATE, momentum=0, weight_decay=0, foreach=False)
    trace = []
    for step in range(STEPS + 1):
        optimizer.zero_grad(set_to_none=True)

        # 1. Loss. One value per question, then their arithmetic mean.
        scores = similarities(W, Q, D)
        losses = F.cross_entropy(SCALE * scores, labels, reduction="none")
        loss = losses.mean()
        if not loss.isfinite():
            raise ArithmeticError("Non-finite training loss")
        state = dict(step=step, loss=loss.item(), w00=W[0, 0].item(),
                     q4_loss=losses[Q4].item(), q4_scores=scores[Q4].detach().tolist())
        trace.append(state)
        if step == STEPS:
            break  # record the final state without an extra update

        # 2. Gradient. Stop on the next line to inspect W.grad and W.
        loss.backward()
        gradient00 = W.grad[0, 0].item()
        if not W.grad.isfinite().all():
            raise ArithmeticError("Non-finite gradient")
        before_step = W[0, 0].item()

        # 3. Optimizer. Update all 16,384 entries using the five-question mean.
        optimizer.step()
        after_step = W[0, 0].item()
        state.update(gradient00=gradient00, before_step=before_step, after_step=after_step)
    return W.detach().clone(), trace


def run(folder=DATA):
    train_rows, Q, D, labels = training_inputs(folder)
    baseline = torch.eye(DIM, dtype=DTYPE)
    expected = torch.tensor([r["scoresBefore"] for r in train_rows], dtype=DTYPE)
    torch.testing.assert_close(similarities(baseline, Q, D), expected, atol=1e-6, rtol=0)
    probe = probe_q4(Q, D, labels)
    W, trace = fit(Q, D, labels)

    # 4. Evaluation. Open the other 48 questions only after the final update.
    held = json.loads((folder / "heldout.json").read_text(encoding="utf-8"))["questions"]
    rows = train_rows + held
    queries = vectors(rows)
    before = similarities(baseline, queries, D)
    after = similarities(W, queries, D)
    reference = torch.tensor([r["scoresBefore"] for r in rows], dtype=DTYPE)
    torch.testing.assert_close(before, reference, atol=1e-6, rtol=0)
    groups, detail = evaluate(rows, DOC_IDS, before.tolist(), after.tolist())
    report = dict(steps=STEPS, rate=RATE, scale=SCALE, dimension=DIM, probe=probe, trace=trace,
                  max_baseline_error=(before - reference).abs().max().item(),
                  groups=groups, detail=detail)
    return W, report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true", help="Write results to local_run/")
    args = parser.parse_args()
    torch.set_num_threads(1)
    W, report = run()
    p, log = report["probe"], report["trace"]
    start, end = log[0], log[-1]
    print(f"q4 only: p={p['share']:.6f}  loss={start['q4_loss']:.6f}  dL/dW[0,0]={p['gradient']:+.8f}")
    print(f"1  Mean loss      {start['loss']:.8f} -> {end['loss']:.8f} in {STEPS} updates")
    print(f"2  First gradient {start['gradient00']:+.8f} for W[0,0] over all five questions")
    print(f"3  First step     {start['before_step']:.8f} -> {start['after_step']:.8f}")
    print("4  Evaluation     before -> after")
    print_table(report["groups"])
    print(f"Max baseline error across 159 scores: {report['max_baseline_error']:.3g}")
    if args.save:
        output = ROOT / "local_run"
        output.mkdir(exist_ok=True)
        for name, result in (("report", report), ("W", dict(W=W.tolist(), layout="W @ q"))):
            (output / (name + ".json")).write_text(
                json.dumps(result, indent=2, allow_nan=False) + "\n", encoding="utf-8")
        print("Saved report.json and W.json in", output)


if __name__ == "__main__":
    main()
