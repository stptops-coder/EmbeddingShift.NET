"""Small checks for the packaged experiment. No external dependencies."""
import unittest
from unittest.mock import patch
from replay import batch, compute, read, verify, winner


class TestInside(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.q, cls.history, cls.a, cls.b = compute()

    def test_reference(self):
        self.assertLess(verify(self.history, self.a, self.b), 1e-5)
        patch_data = read("reference/gamma")
        self.assertEqual(patch_data["tensor"], read("cases")["config"]["weight"])
        self.assertEqual(patch_data["values"], read("reference/run")["trace"][-1]["gamma"])
        self.assertEqual(128, sum(x != y for x, y in zip(self.history[0][1], self.history[-1][1])))

    def test_labels_outside_training_cannot_change_weights(self):
        data = read("cases")
        for q in data["questions"]:
            if q["split"] != "train":
                q["target"] = (q["target"] + 1) % 3
        with patch("replay.read", side_effect=lambda n: data if n == "cases" else read(n)):
            self.assertEqual(self.history, compute()[1])

    def test_new_text_rejected(self):
        data = read("cases")
        data["questions"][0]["text"] += "?"
        with patch("replay.read", side_effect=lambda n: data if n == "cases" else read(n)):
            with self.assertRaises(ValueError):
                compute()

    def test_numerical_gradient(self):
        f = read("reference/features")
        labels = [r["target"] for r in self.q if r["split"] == "train"]
        def loss(coord, eps):
            g = f["start"][:]
            g[coord] += eps
            return batch(f["z"][:8], g, f["bias"], labels, read("cases")["config"]["logit_scale"])[0]
        for k in (0, 10, 64, 119, 127):
            diff = (loss(k, 1e-5) - loss(k, -1e-5)) / 2e-5
            self.assertAlmostEqual(diff, self.history[0][2][k], places=7)

    def test_top1_and_split(self):
        for split, expected in {"train": (5, 5, 5), "P": (12, 10, 10),
                                "N": (18, 16, 15), "T": (18, 11, 11)}.items():
            ids = [i for i, v in enumerate(self.q) if v["split"] == split]
            result = [sum(winner(s[i]) == self.q[i]["target"] for i in ids) for s in (self.a, self.b)]
            self.assertEqual((len(ids), *result), expected)
        self.assertEqual(["N16"], [q["id"] for q, u, v in zip(self.q, self.a, self.b) if winner(u) != winner(v)])
        self.assertEqual([6, 6, 6], [sum(q["split"] == "T" and q["target"] == k for q in self.q)
                                     for k in range(3)])


class TestModelRestore(unittest.TestCase):
    def test_only_missing_file_is_fetched_and_checked(self):
        import hashlib
        import io
        import tempfile
        from pathlib import Path
        import train

        samples = {"config.json": b"local", "tokenizer.json": b"remote"}
        hashes = {k: hashlib.sha256(v).hexdigest() for k, v in samples.items()}
        with tempfile.TemporaryDirectory() as directory, patch.object(train, "FILES", hashes):
            folder = Path(directory)
            (folder / "config.json").write_bytes(samples["config.json"])
            with patch.object(train, "urlopen", return_value=io.BytesIO(samples["tokenizer.json"])) as request:
                train.ensure_files(folder, download=True)
                train.ensure_files(folder, download=True)
                train.ensure_files(folder, download=False)
                url = f"https://huggingface.co/{train.CFG['model']}/resolve/{train.CFG['revision']}/tokenizer.json"
                request.assert_called_once_with(url, timeout=100)
            self.assertEqual((folder / "tokenizer.json").read_bytes(), samples["tokenizer.json"])

    def test_corrupt_file_is_not_overwritten(self):
        import tempfile
        from pathlib import Path
        import train

        with tempfile.TemporaryDirectory() as directory, patch.object(train, "urlopen") as request:
            folder = Path(directory)
            path = folder / next(iter(train.FILES))
            path.write_bytes(b"bad")
            with self.assertRaises(ValueError):
                train.ensure_files(folder, download=True)
            self.assertEqual(path.read_bytes(), b"bad")
            request.assert_not_called()


if __name__ == "__main__":
    unittest.main()
