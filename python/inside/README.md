# Fine-tune the final BERT LayerNorm on Mini-Insurance

All five training queries already retrieve the correct policy at rank one.
Can a wider score margin improve retrieval on other queries? This experiment
updates only the 128 scale parameters in the last LayerNorm of a shared BERT
encoder. Both the query embeddings and the policy embeddings can change.

## Replay the experiment offline

Run these commands from `python/inside` with Python 3.10 or later. The replay
and tests use the standard library and the checked-in reference data.

```sh
python -B replay.py
python -B test_spike.py -v
```

`replay.py` reconstructs the last scaling operation from saved features.
It computes the cross-entropy gradient for both sides of the cosine score
and repeats 20 full-batch updates. It checks the first gradient, the loss
and scale values at each step, and all initial and final scores against
the PyTorch run. New texts require a full encoder pass.

## Train from the source texts

Use 64-bit CPython 3.12 for the CPU package versions in `requirements-full.txt`.
On Windows, run the following commands in PowerShell.

```powershell
py -3.12 restore.py
.\.venv\Scripts\python.exe train.py
```

On Linux x86-64, use the following commands.

```sh
python3.12 restore.py
./.venv/bin/python train.py
```

`restore.py` downloads missing model files from the pinned revision, checks
their SHA-256 digests and installs the dependencies in a local virtual
environment. Use `--model-only` to skip package installation, or
`--check-model` to verify existing files offline. A file with an unexpected
digest stops the restore.

`train.py` uses local model files by default. It writes `features.json`,
`gamma.json` and `run.json` under `local_run/`, replacing previous output
there. Use `--output` to select another directory. The base model and
checked-in references stay unchanged with the default settings.

## Training and evaluation

The encoder pools the last non-padding token of each text and normalizes
the resulting vector. Each query has one target among three policies.
The loss is mean cross-entropy over the five training queries, with cosine
scores scaled by 16. Dropout is disabled. Full-batch SGD updates
`encoder.layer.1.output.LayerNorm.weight` at a learning rate of 0.6.
All other parameters remain frozen.

The recorded run changed 128 of 4,385,920 parameters. Mean training loss
fell from 0.286768 to 0.153479. Top-1 on the primary evaluation set T was
unchanged. Across all 48 held-out queries, correct first results fell from
37 to 36. Query N16 was the only one whose first result changed.

| Query set | Before | After 20 updates |
| --- | ---: | ---: |
| Training | 5/5 | 5/5 |
| P | 10/12 | 10/12 |
| N | 16/18 | 15/18 |
| T | 11/18 | 11/18 |

The sample is small and synthetic. The lower training loss gives no
evidence of better retrieval on the held-out queries.

## Data and model

The three policies and five training queries come from the
[Mini-Insurance samples](https://github.com/stptops-coder/EmbeddingShift.NET/tree/98cd2696b56260cfe6f6582906223f61121f2d74/samples/insurance).
`cases.json` records the evaluation queries, zero-based target indices,
model revision and training settings.

The model is [NeuML/bert-tiny-sts-last-pooling](https://huggingface.co/NeuML/bert-tiny-sts-last-pooling/tree/d13ecc9ebcdb628f3c556406cb22f9b33fbe46fa)
under the [Apache License 2.0](LICENSE-model.txt). The reference data
include features and parameters derived from this revision.
`reference/gamma.json` contains the 128 modified scale values.
`reference/run.json` records the optimization trace and retrieval scores.
The five original model files are restored separately.
