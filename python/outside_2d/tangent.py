"""One trainable entry of a 2 x 2 query matrix. Run with Python 3.12 and PyTorch."""
import torch
import torch.nn.functional as F

DTYPE = torch.float64
QUERY = torch.tensor([0.8, 0.6], dtype=DTYPE)
DOCUMENTS = torch.eye(2, dtype=DTYPE)  # row 0 is the target, row 1 is the competitor
TARGET = torch.tensor([0])
RATE = 0.01


def forward(w):
    # w is W[0,0]. The other three entries are constants.
    W = torch.diag(torch.stack((w, torch.ones_like(w))))
    shifted = W @ QUERY
    unit_query = F.normalize(shifted, dim=0)
    scores = DOCUMENTS @ unit_query
    loss = F.cross_entropy((16.0 * scores).unsqueeze(0), TARGET)
    return loss, scores


def difference(w, h):
    """Slope of the secant between w - h and w + h, without Autograd."""
    with torch.no_grad():
        left, _ = forward(w - h)
        right, _ = forward(w + h)
    return ((right - left) / (2 * h)).item()


def experiment():
    w = torch.tensor(1.0, dtype=DTYPE, requires_grad=True)
    optimizer = torch.optim.SGD([w], lr=RATE, momentum=0, weight_decay=0)
    optimizer.zero_grad(set_to_none=True)
    before = w.item()

    # 1. Loss. Look at the two scores and the one loss.
    loss, scores = forward(w)
    slopes = [(h, difference(w, h)) for h in (0.1, 0.01, 0.001, 0.00001)]

    # 2. Gradient. Stop on the line AFTER backward.
    loss.backward()
    gradient = w.grad.item()
    after_backward = w.item()

    # 3. Optimizer. Only here is w changed.
    optimizer.step()
    after_step = w.item()

    # 4. Check the same question again. This is not a generalization test.
    with torch.no_grad():
        new_loss, new_scores = forward(w)
    return dict(before=before, after_backward=after_backward, after_step=after_step,
                gradient=gradient, slopes=slopes, loss=loss.item(), new_loss=new_loss.item(),
                scores=scores.tolist(), new_scores=new_scores.tolist())


if __name__ == "__main__":
    r = experiment()
    print(f"1  Loss           {r['loss']:.8f}   scores {r['scores']}")
    for h, slope in r["slopes"]:
        print(f"   h={h:<8g}    slope {slope:+.9f}")
    print(f"2  Gradient       {r['gradient']:+.9f}   w after backward {r['after_backward']:.9f}")
    print(f"3  Optimizer      {r['before']:.9f} -> {r['after_step']:.9f}")
    print(f"4  Same question  loss {r['new_loss']:.8f}   scores {r['new_scores']}")
