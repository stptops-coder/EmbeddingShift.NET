# Check a query gradient in two dimensions

Can a correct first result still produce a gradient? This example compares
a central finite difference with the derivative computed by PyTorch, then
takes one gradient descent step.

The query is (0.8, 0.6). The unit vectors (1, 0) and (0, 1) represent the
target and its competitor. Only the first diagonal entry of a 2 by 2 identity
matrix can change. Normalize the resulting query (0.8 * w, 0.6), multiply
the two cosine scores by 16 and apply cross-entropy with the first document
as the target.

## Run locally

Use a virtual environment with 64-bit Python 3.12. Run these commands from
this directory with the environment activated. The first command installs
the CPU build of PyTorch. The second resolves the remaining dependencies.

```sh
python -m pip install --only-binary=:all: --no-deps --index-url https://download.pytorch.org/whl/cpu torch==2.8.0+cpu
python -m pip install --only-binary=:all: -r requirements.txt
python -B tangent.py
python -B test_tangent.py -v
```

The example runs offline after installation. It has no model or data files.

## Inspect one step

1. Inspect `forward(w)` at w = 1. The loss is approximately 0.03995333.
2. Compare `difference(w, h)` with `w.grad` immediately after
   `loss.backward()`. The derivative is approximately -0.42110985.
   The parameter is still 1.
3. Inspect `w` after `optimizer.step()`. With a learning rate of 0.01,
   it reaches approximately 1.00421110.
4. Compute the loss again. It falls to 0.03822285 while the first document
   keeps its rank. This checks one training example only.
