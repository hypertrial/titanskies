import json
import plistlib
from types import SimpleNamespace

import pytest
from research.wind_trace import service


def test_install_and_remove_own_job(tmp_path, monkeypatch):
    plist = tmp_path / "agent.plist"
    calls = []
    monkeypatch.setattr(service, "_plist", lambda: plist)
    monkeypatch.setattr(service.sys, "platform", "darwin")
    monkeypatch.setattr(service, "_manifest", lambda: {})

    def run(*args):
        calls.append(args)
        return SimpleNamespace(returncode=1 if args[0] == "print" else 0, stderr="")

    monkeypatch.setattr(service, "_run", run)
    assert service.install(tmp_path)["installed"]
    payload = plistlib.loads(plist.read_bytes())
    assert payload["StartInterval"] == 3600
    assert payload["RunAtLoad"] is True
    assert "--directory" in (tmp_path / "service" / "launcher.py").read_text()
    with pytest.raises(FileExistsError):
        service.install(tmp_path)
    assert service.remove(tmp_path)["removed"]
    assert not plist.exists()
    assert any(call[0] == "bootout" for call in calls)


def test_refuses_to_remove_changed_plist(tmp_path, monkeypatch):
    plist = tmp_path / "agent.plist"
    monkeypatch.setattr(service, "_plist", lambda: plist)
    (tmp_path / "service").mkdir()
    (tmp_path / "service" / "launchd.json").write_text(json.dumps({"plist": str(plist), "plist_sha256": "wrong"}))
    plist.write_bytes(b"unrelated")
    with pytest.raises(ValueError):
        service.remove(tmp_path)
    assert plist.read_bytes() == b"unrelated"
