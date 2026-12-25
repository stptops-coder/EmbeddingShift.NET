# Evaluate a linear query adapter on Mini-Insurance

Learn a shared 128 by 128 matrix on five labeled queries and compare
retrieval on 48 held-out queries. The input embeddings and document index
stay fixed. Training and evaluation require no encoder or model download.

## Run locally

Use a virtual environment with 64-bit Python 3.12. Run these commands from
this directory with the environment activated. The first command installs
the CPU build of PyTorch. The second resolves the remaining dependencies.

```sh
python -m pip install --only-binary=:all: --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu
python -m pip install --only-binary=:all: -r requirements.txt
python -B train.py
python -B test_matrix.py -v
```

Use `python -B train.py --save` to replace the optional local outputs
`local_run/W.json` and `local_run/report.json`. Both files are ignored.

## Experiment

Start from the identity matrix and normalize each transformed query.
The rows of `Q` are query vectors, so `Q @ W.T` applies the matrix to
each query. The dot products with the three unit document vectors give
the cosine scores.

For q4, the target starts in first place by just 0.01847. Inspect
`probe_q4` to see why the loss is still 0.563906. The derivative for
the first matrix entry is about -0.012401 for q4 alone.

In `fit`, scale scores by 16 and average the cross-entropy across q1 to q5.
At the first step, the corresponding mean derivative is about -0.002185.
Run 20 full-batch SGD updates at learning rate 0.01, with zero momentum
and weight decay. Only the matrix changes. The program opens the held-out
file after the final update.

## Results and limitations

Mean training loss decreases from 0.286768 to 0.177145. All five training
queries retain their correct first result. On the held-out queries the
number of correct first results decreases from 37 to 36.

| Set | Baseline | Adapted | Gained | Lost |
| --- | ---: | ---: | --- | --- |
| P | 10/12 | 8/12 | - | P04, P10 |
| N | 16/18 | 16/18 | - | - |
| T | 11/18 | 12/18 | T14 | - |

Each query has one relevant document. The report includes top-1 accuracy,
mean reciprocal rank and nDCG@3. Ties preserve input order. The small
synthetic evaluation sets have also been used in prior experiments.
The results do not establish an improvement on new data.

## Data

The three policies and five training queries match the
[Mini-Insurance samples](https://github.com/stptops-coder/EmbeddingShift.NET/tree/98cd2696b56260cfe6f6582906223f61121f2d74/samples/insurance).
The inputs include their original normalized embeddings and the embeddings
of 48 synthetic evaluation queries, obtained from
[NeuML/bert-tiny-sts-last-pooling](https://huggingface.co/NeuML/bert-tiny-sts-last-pooling/tree/d13ecc9ebcdb628f3c556406cb22f9b33fbe46fa)
before any fine-tuning. The source metadata identifies the model revision
and the SHA-256 digest of the 56 UTF-8 texts joined by line feeds, in
document, training and evaluation order.

The identity baseline must match all 159 reference scores within an
absolute tolerance of 1e-6. Tests also compare the initial gradient with
an independent calculation and verify that changing held-out labels
does not affect the learned matrix.
