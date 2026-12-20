"""Offline publication and input-integrity checks."""

import hashlib
import json
from xml.etree import ElementTree

import pytest
from research.mount_baker.__main__ import REPO, initialize
from research.mount_baker.sources import inputs


def test_workspace_is_a_standalone_copy(tmp_path):
    root = initialize(tmp_path / "study")
    assert (root / "baker-rerun/model/build.sh").stat().st_mode & 0o111
    assert (root / "baker-full/forecast/event2024/experiment.py").is_file()
    assert not any(p.is_symlink() for p in root.rglob("*"))
    for source in root.rglob("*.py"):
        compile(source.read_bytes(), str(source), "exec")
    with pytest.raises(ValueError):
        initialize(root)
    with pytest.raises(ValueError):
        initialize(REPO / "accidental-cache")


def test_input_replay_never_accepts_a_changed_snapshot(tmp_path):
    source = tmp_path / "source"
    source.write_bytes(b"synthetic")
    dest = tmp_path / "study" / "snapshot"
    sha = hashlib.sha256(source.read_bytes()).hexdigest()
    with pytest.raises(ValueError, match="Downloaded input"):
        inputs.fetch(dest, source.as_uri(), "0" * 64)
    assert not list(dest.parent.iterdir())
    inputs.fetch(dest, source.as_uri(), sha)
    source.unlink()
    inputs.fetch(dest, source.as_uri(), sha)
    dest.write_bytes(b"revision")
    with pytest.raises(ValueError, match="Existing input"):
        inputs.fetch(dest, source.as_uri(), sha)
    assert dest.read_bytes() == b"revision"


def test_public_summary_links_to_the_study():
    web = REPO / "docs/research/mount-baker/web"
    summary = json.loads((web / "summary.json").read_text())
    assert (REPO / summary["source"]).resolve() == web.parent / "README.md"
    assert (REPO / summary["source"]).is_file()
    assert "downstream" in " ".join(summary["limitations"])
    assert len(summary["metrics"]) == 3
    assert ElementTree.parse(web / "figure.svg").getroot().get("viewBox")
