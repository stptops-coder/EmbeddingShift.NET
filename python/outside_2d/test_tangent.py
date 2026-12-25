import math
import unittest

import torch

from tangent import DOCUMENTS, DTYPE, QUERY, RATE, difference, experiment, forward


class TangentTests(unittest.TestCase):
    def test_identity_and_probability(self):
        loss, scores = forward(torch.tensor(1.0, dtype=DTYPE))
        torch.testing.assert_close(scores, QUERY)
        self.assertAlmostEqual(loss.item(), math.log1p(math.exp(-16 * 0.2)), places=12)

    def test_secant_matches_autograd(self):
        for value in (0.8, 1.0, 1.2):
            w = torch.tensor(value, dtype=DTYPE, requires_grad=True)
            loss, _ = forward(w)
            loss.backward()
            self.assertAlmostEqual(w.grad.item(), difference(w, 1e-6), places=7)

    def test_single_update_and_frozen_inputs(self):
        q, docs = QUERY.clone(), DOCUMENTS.clone()
        r = experiment()
        self.assertEqual(r["after_backward"], r["before"])
        self.assertLess(r["gradient"], 0)
        self.assertAlmostEqual(r["after_step"], r["before"] - RATE * r["gradient"], places=13)
        self.assertLess(r["new_loss"], r["loss"])
        for scores in (r["scores"], r["new_scores"]):
            self.assertGreater(scores[0], scores[1])
        self.assertTrue(torch.equal(q, QUERY) and torch.equal(docs, DOCUMENTS))


if __name__ == "__main__":
    unittest.main()
