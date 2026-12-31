import copy
import hashlib
import io
import json
import subprocess
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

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


class EndToEndVerificationTests(unittest.TestCase):
    def fixture(self, duplicate=False):
        def zipped(entries):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w") as archive:
                for name, body in entries:
                    archive.writestr(name, body)
            return buffer.getvalue()

        entries = [("Source412-v1/verify.py", "pass")]
        if duplicate:
            entries.append(entries[0])
        data = {
            v.ORIGINAL: zipped(entries),
            v.COMPANION: zipped([("bettong41/README.md", "companion")]),
            "README.md": b"release",
        }
        commit = "a" * 40
        hashes = {name: v.digest(value) for name, value in data.items()}
        record = {
            "schema": "source412.release-verification/2",
            "tag": v.TAG,
            "commit": commit,
            "assets": hashes,
            "key_checks": ["check"],
            "tools": ["python"],
            "limitations": ["scope"],
        }
        data["verification.json"] = json.dumps(record).encode()
        data["SHA256SUMS"] = "".join(f"{v.digest(value)}  {name}\n" for name, value in data.items()).encode()
        assets = [
            {"id": i, "name": name, "size": len(value), "state": "uploaded", "browser_download_url": "https://github.com/" + name}
            for i, (name, value) in enumerate(data.items())
        ]
        release = {"id": 7, "tag_name": v.TAG, "draft": False, "prerelease": False, "immutable": True, "assets": assets}
        return data, release, commit

    def run_verify(self, data, releases, commits, replay_error=None):
        with (
            patch.object(v, "ORIGINAL_SHA", v.digest(data[v.ORIGINAL])),
            patch.object(v, "COMPANION_SHA", v.digest(data[v.COMPANION])),
            patch.object(v, "api", side_effect=releases),
            patch.object(v, "release_commit", side_effect=commits),
            patch.object(v, "fetch", side_effect=lambda url, limit: data[url.rsplit("/", 1)[-1]]),
            patch.object(v.subprocess, "run", side_effect=replay_error) as replay,
        ):
            v.verify(v.digest(data["SHA256SUMS"]), "a" * 40)
            return replay.call_count

    def test_offline_candidate_and_inventory_failures(self):
        data, _, commit = self.fixture()
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            for name, value in data.items():
                (root / name).write_bytes(value)
            with (patch.object(v, "ORIGINAL_SHA", v.digest(data[v.ORIGINAL])),
                  patch.object(v, "COMPANION_SHA", v.digest(data[v.COMPANION])),
                  patch.object(v.subprocess, "run") as replay):
                v.offline(root, v.digest(data["SHA256SUMS"]), commit)
                replay.assert_called_once()
                (root / "extra").write_bytes(b"x")
                with self.assertRaisesRegex(ValueError, "inventory"):
                    v.offline(root, v.digest(data["SHA256SUMS"]), commit)
                (root / "extra").unlink()
                (root / v.COMPANION).write_bytes(b"changed")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    v.offline(root, v.digest(data["SHA256SUMS"]), commit)

    def test_success_and_tag_changes(self):
        data, release, commit = self.fixture()
        self.assertEqual(self.run_verify(data, [release, release], [commit, commit]), 1)
        for commits in (["b" * 40], [commit, "b" * 40]):
            with self.subTest(commits=commits), self.assertRaisesRegex(ValueError, "tag"):
                self.run_verify(data, [release], commits)

    def test_unpublished_or_mutable_release_rejected(self):
        data, release, commit = self.fixture()
        for field, value in (("draft", True), ("prerelease", True), ("immutable", False), ("tag_name", "other")):
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.run_verify(data, [release | {field: value}], [commit])

    def test_changed_release_inventory_rejected(self):
        data, release, commit = self.fixture()
        changed = copy.deepcopy(release)
        changed["assets"][0]["id"] += 100
        with self.assertRaisesRegex(ValueError, "release changed"):
            self.run_verify(data, [release, changed], [commit, commit])

    def test_failed_replay_propagates(self):
        data, release, commit = self.fixture()
        with self.assertRaises(subprocess.CalledProcessError):
            self.run_verify(data, [release], [commit], subprocess.CalledProcessError(1, "verify.py"))

    def test_duplicate_zip_member_rejected_in_verify(self):
        with self.assertWarns(UserWarning):
            data, release, commit = self.fixture(duplicate=True)
        with self.assertRaisesRegex(ValueError, "duplicate archive path"):
            self.run_verify(data, [release], [commit])


if __name__ == "__main__":
    unittest.main()
