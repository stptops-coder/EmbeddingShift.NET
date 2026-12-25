"""Full, optional PyTorch run. Texts stay local. Model download requires an explicit flag."""
import argparse
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
DATA = json.loads((ROOT / "cases.json").read_text(encoding="utf-8"))
CFG = DATA["config"]
FILES = {
    "model.safetensors": "68e383c0b8687049f44bab69c24eefc72cf382154736c3607a375dc8e82db181",
    "config.json": "d28109e3f5e74d7bdde03d1124542ee4e487993390dc07d20c875a2e7cc04bf7",
    "tokenizer_config.json": "e711904cac23112776b678356ccf702cf934babaa01125f698ac43bf9ad38e73",
    "special_tokens_map.json": "b6d346be366a7d1d48332dbc9fdf3bf8960b5d879522b7799ddba59e76237ee3",
    "tokenizer.json": "91f1def9b9391fdabe028cd3f3fcc4efd34e5d1f08c3bf2de513ebb5911a1854",
}


def ensure_files(path, download):
    for name, digest in FILES.items():
        dest = path / name
        if not dest.exists() and download:
            url = f"https://huggingface.co/{CFG['model']}/resolve/{CFG['revision']}/{name}"
            with urlopen(url, timeout=100) as response:
                raw = response.read(20_000_000)
            if hashlib.sha256(raw).hexdigest() != digest:
                raise ValueError(f"Unexpected data for {name}")
            path.mkdir(exist_ok=True, parents=True)
            dest.write_bytes(raw)
        if not dest.exists():
            raise SystemExit("Local model missing. No automatic download. See README.md or run replay.py.")
        if hashlib.sha256(dest.read_bytes()).hexdigest() != digest:
            raise ValueError(f"Wrong revision or damaged file: {name}")


def run(model_dir, output):
    import torch
    import torch.nn.functional as F
    from transformers import BertModel, BertTokenizerFast
    torch.set_num_threads(1)
    torch.manual_seed(CFG["seed"])
    tok = BertTokenizerFast.from_pretrained(model_dir, local_files_only=True)
    net = BertModel.from_pretrained(model_dir, local_files_only=True, use_safetensors=True,
                                    attn_implementation="eager")
    net.eval()  # Disable dropout. Gradients are still possible.
    net.requires_grad_(False)
    last = net.encoder.layer[-1].output.LayerNorm
    gamma = last.weight
    gamma.requires_grad_(True)  # Only 128 existing values participate in SGD.
    assert net.get_parameter(CFG["weight"]) is gamma
    original = {name: p.detach().clone() for name, p in net.named_parameters()}
    before = gamma.detach().clone()
    n_total = sum(p.numel() for p in net.parameters())
    assert sum(p.numel() for p in net.parameters() if p.requires_grad) == 128
    docs = DATA["documents"]
    questions = DATA["questions"]
    train = [r for r in questions if r["split"] == "train"]
    assert len(docs) == 3 and len(train) == 5
    assert len(set(q["text"] for q in questions)) == len(questions)

    def inputs(rows):
        tokens = tok([r["text"] for r in rows], padding=True, return_tensors="pt")
        assert tokens.input_ids.shape[1] <= net.config.max_position_embeddings
        idx = (torch.arange(len(rows)), tokens.attention_mask.sum(1) - 1)
        return tokens, idx

    def encode(batch):
        # The model card specifies last-token pooling. Never select padding.
        tokens, idx = batch
        h = net(**tokens).last_hidden_state[idx]
        return F.normalize(h, dim=1)

    batch = inputs(docs + train)
    labels = torch.tensor([q["target"] for q in train])
    optimizer = torch.optim.SGD([gamma], lr=CFG["lr"], foreach=False)
    trace = []
    for step in range(CFG["steps"] + 1):
        optimizer.zero_grad(set_to_none=True)
        v = encode(batch)
        scores = v[3:] @ v[:3].T
        loss = F.cross_entropy(CFG["logit_scale"] * scores, labels)
        trace.append(dict(step=step, loss=loss.item(), gamma=gamma.detach().tolist(),
                          trainScores=scores.detach().tolist()))
        if step == CFG["steps"]:
            break
        loss.backward()
        assert gamma.grad.isfinite().all() and gamma.grad.norm() > 0
        if step == 0:
            gradient = gamma.grad.tolist()
        optimizer.step()

    # Lock the end point before accessing the other question sets.
    after = gamma.detach().clone()
    changed = {n: (original[n] != p).sum().item() for n, p in net.named_parameters()
               if not torch.equal(original[n], p)}
    assert list(changed) == [CFG["weight"]]
    all_texts = inputs(docs + questions)

    # Export inputs to the last affine scaling for the small offline version.
    def keep_z(module, args):
        x = args[0][all_texts[1]]
        cache.append(F.layer_norm(x, module.normalized_shape, eps=module.eps))

    def predict():
        v = encode(all_texts)
        return v, v[3:] @ v[:3].T

    cache = []
    with torch.no_grad():
        hook = last.register_forward_pre_hook(keep_z)
        try:
            v1, s1 = predict()
        finally:
            hook.remove()
        z = cache[0]
        gamma.copy_(before)
        v0, s0 = predict()
        gamma.copy_(after)
        for g, ref in [(before, v0), (after, v1)]:
            approx = F.normalize(z * g + last.bias, dim=1)
            torch.testing.assert_close(approx, ref, rtol=0, atol=1e-6)
        assert torch.equal(net.get_parameter(CFG["weight"]), after)
        assert s0.isfinite().all() and s1.isfinite().all()

    print("BERT parameters:", n_total, "changed:", changed)
    print("Training loss, start / end:", trace[0]["loss"], trace[-1]["loss"])
    for split in ["train", "P", "N", "T"]:
        ids = [i for i, q in enumerate(questions) if q["split"] == split]
        for s in [s0, s1]:
            for i in ids:
                assert s[i].topk(2).values.diff().abs().item() > 1e-7
        a, b = [{questions[i]["id"] for i in ids if s[i].argmax().item() ==
                 questions[i]["target"]} for s in (s0, s1)]
        print(split, len(ids), "Top 1:", len(a), "->", len(b),
              "won:", sorted(b - a), "lost:", sorted(a - b))
    result = dict(total=n_total, changed=changed, gradient=gradient, trace=trace,
                  scoresBefore=s0.tolist(), scoresAfter=s1.tolist())
    replay = dict(z=z.tolist(), bias=last.bias.tolist(), start=before.tolist(),
                  ids=[r["id"] for r in docs + questions],
                  textHash=hashlib.sha256("\n".join(r["text"] for r in docs+questions).encode()).hexdigest())
    patch = dict(model=CFG["model"], revision=CFG["revision"],
                 tensor=CFG["weight"], values=after.tolist())
    output.mkdir(exist_ok=True, parents=True)
    for name, info in [("run", result), ("features", replay), ("gamma", patch)]:
        (output / (name + ".json")).write_text(json.dumps(info, allow_nan=False, separators=(",", ":"))+"\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, default=ROOT / "model")
    parser.add_argument("--download-model", action="store_true", help="Download only missing, pinned files (18.27 MB total)")
    parser.add_argument("--output", type=Path, default=ROOT / "local_run")
    args = parser.parse_args()
    ensure_files(args.model_dir, args.download_model)
    run(args.model_dir, args.output)
