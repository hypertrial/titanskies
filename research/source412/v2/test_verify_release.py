import hashlib
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import verify_release as v


class VerificationTests(unittest.TestCase):
    def manifest(self):
        commit = "a" * 40
        hashes = {v.ORIGINAL: v.ORIGINAL_SHA, v.COMPANION: v.COMPANION_SHA, "README.md": "c" * 64}
        record = {
            "schema": "source412.release-verification/2",
            "tag": v.TAG,
            "commit": commit,
            "assets": hashes,
            "key_checks": ["check"],
            "tools": ["python"],
            "limitations": ["scope"],
        }
        raw = json.dumps(record).encode()
        lines = "".join(f"{h}  {name}\n" for name, h in hashes.items())
        sums = (lines + f"{hashlib.sha256(raw).hexdigest()}  verification.json\n").encode()
        return sums, raw, hashlib.sha256(sums).hexdigest(), commit

    def test_manifest_binds_commit_and_independent_digest(self):
        sums, raw, trusted, commit = self.manifest()
        self.assertEqual(v.check_manifest(sums, raw, trusted, commit)[v.ORIGINAL], v.ORIGINAL_SHA)
        for bad_trusted, bad_commit in (("0" * 64, commit), (trusted, "b" * 40)):
            with self.assertRaises(ValueError):
                v.check_manifest(sums, raw, bad_trusted, bad_commit)
        with self.assertRaises(ValueError):
            v.check_manifest(sums + b"\n", raw, trusted, commit)

    def test_duplicate_json_and_sum_entries_rejected(self):
        with self.assertRaises(ValueError):
            v.parse_json(b'{"a":1,"a":2}')
        sums, raw, _, commit = self.manifest()
        sums += sums.splitlines(keepends=True)[0]
        with self.assertRaises(ValueError):
            v.check_manifest(sums, raw, hashlib.sha256(sums).hexdigest(), commit)

    def test_safe_extraction_rejects_traversal_and_links(self):
        for name, mode in (("../escape", 0), ("/absolute", 0), ("link", 0o120777)):
            with self.subTest(name=name), tempfile.TemporaryDirectory() as temp:
                root = Path(temp)
                with zipfile.ZipFile(root / "bad.zip", "w") as z:
                    info = zipfile.ZipInfo(name)
                    info.external_attr = mode << 16
                    z.writestr(info, "payload")
                (root / "out").mkdir()
                with self.assertRaises(ValueError):
                    v.safe_extract(root / "bad.zip", root / "out")
                self.assertFalse((root / "escape").exists())

    def test_extracts_regular_file_and_rejects_duplicates(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            with zipfile.ZipFile(root / "good.zip", "w") as z:
                z.writestr("dir/data", "value")
            (root / "out").mkdir()
            v.safe_extract(root / "good.zip", root / "out")
            self.assertEqual((root / "out/dir/data").read_text(), "value")
            with zipfile.ZipFile(root / "bad.zip", "w") as z:
                z.writestr("x", "one")
                z.writestr("x", "two")
            (root / "out2").mkdir()
            with self.assertRaises(ValueError):
                v.safe_extract(root / "bad.zip", root / "out2")


if __name__ == "__main__":
    unittest.main()
