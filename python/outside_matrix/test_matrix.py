import json
import shutil
import tempfile
import unittest
from pathlib import Path

import torch
import torch.nn.functional as F

import train
from evaluation import metrics, ranking


class OutsideTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        torch.set_num_threads(1)
        cls.W, cls.report = train.run()

    def test_reference_and_shape(self):
        self.assertEqual(self.W.shape, (128, 128))
        self.assertFalse(self.W.requires_grad)
        self.assertLess(self.report["max_baseline_error"], 1e-6)
        self.assertEqual(len(self.report["detail"]), 53)
        self.assertEqual([self.report["groups"][s]["before"]["hits"]
                          for s in ("train", "P", "N", "T")], [5, 10, 16, 11])

    def test_q4_one_entry(self):
        p = self.report["probe"]
        left, middle, right = p["points"]
        self.assertAlmostEqual(p["share"], 0.56898248, places=7)
        self.assertAlmostEqual(middle["loss"], 0.56390564, places=7)
        for point in p["points"]:
            self.assertEqual(max(point["scores"]), point["scores"][1])
        slope = (right["loss"] - left["loss"]) / (right["w"] - left["w"])
        self.assertAlmostEqual(slope, p["gradient"], places=7)
        self.assertAlmostEqual(p["gradient"], -0.01240057, places=7)

    def test_all_gradients_of_first_step_and_frozen_inputs(self):
        _, Q, D, labels = train.training_inputs(train.DATA)
        q0, d0 = Q.clone(), D.clone()
        W = torch.eye(128, dtype=train.DTYPE, requires_grad=True)
        loss = F.cross_entropy(16 * train.similarities(W, Q, D), labels)
        loss.backward()
        # Independent derivative at identity. Project onto each unit query's tangent plane.
        self.assertTrue(torch.equal(W.detach(), torch.eye(128, dtype=train.DTYPE)))
        with torch.no_grad():
            p = (16 * Q @ D.T).softmax(dim=1)
            u = 16 * (p @ D - D[labels])
            projected = u - (u * Q).sum(dim=1, keepdim=True) * Q
            expected = projected.T @ Q / len(Q)
        torch.testing.assert_close(W.grad, expected, rtol=0, atol=1e-12)
        trained, _ = train.fit(Q, D, labels)
        self.assertTrue(torch.equal(q0, Q) and torch.equal(d0, D))
        self.assertFalse(Q.requires_grad or D.requires_grad)
        self.assertTrue(torch.equal(trained, self.W))

    def test_sgd_trace(self):
        trace = self.report["trace"]
        self.assertEqual(len(trace), 21)
        self.assertAlmostEqual(trace[0]["loss"], 0.28676801, places=7)
        self.assertAlmostEqual(trace[-1]["loss"], 0.17714526, places=7)
        for s, t in zip(trace, trace[1:]):
            self.assertEqual(s["w00"], s["before_step"])
            self.assertAlmostEqual(s["w00"] - 0.01 * s["gradient00"], t["w00"], places=13)
            self.assertEqual(t["w00"], s["after_step"])
        self.assertEqual(trace[-1]["w00"], self.W[0, 0].item())

    def test_holdout_answers_cannot_affect_training(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            shutil.copyfile(train.DATA / "train.json", path / "train.json")
            held = json.loads((train.DATA / "heldout.json").read_text(encoding="utf-8"))
            for r in held["questions"]:
                r["target"] = train.DOC_IDS[(train.DOC_IDS.index(r["target"]) + 1) % 3]
            (path / "heldout.json").write_text(json.dumps(held), encoding="utf-8")
            other, report = train.run(path)
        self.assertTrue(torch.equal(self.W, other))
        self.assertEqual(report["trace"], self.report["trace"])
        self.assertNotEqual(report["groups"]["T"], self.report["groups"]["T"])

    def test_training_split_guard(self):
        with tempfile.TemporaryDirectory() as temp:
            data = json.loads((train.DATA / "train.json").read_text(encoding="utf-8"))
            data["questions"][3]["split"] = "T"
            (Path(temp) / "train.json").write_text(json.dumps(data), encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "Training"):
                train.training_inputs(Path(temp))

    def test_metrics_and_ties(self):
        self.assertEqual(ranking([0.6, 0.6, 0.4], ["a", "b", "c"], "b")["rank"], 2)
        result = metrics([1, 2, 3])
        self.assertAlmostEqual(result["top1"], 1 / 3)
        self.assertAlmostEqual(result["mrr"], 11 / 18)
        self.assertAlmostEqual(result["ndcg3"], 0.7103099178571526)
        self.assertEqual(metrics([4])["ndcg3"], 0)

    def test_regression_cases(self):
        g = self.report["groups"]
        self.assertEqual([g[k]["after"]["hits"] for k in ("train", "P", "N", "T")], [5, 8, 16, 12])
        self.assertEqual([i for k in g for i in g[k]["won"]], ["T14"])
        self.assertEqual([i for k in g for i in g[k]["lost"]], ["P04", "P10"])


if __name__ == "__main__":
    unittest.main()
