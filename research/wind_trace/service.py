"""Temporary, opt-in macOS collector for the local wind study."""

from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
import tempfile
from pathlib import Path

LABEL = "com.titanskies.wind-propagation-1"
REPO = Path(__file__).resolve().parents[2]


def _plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / (LABEL + ".plist")


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["launchctl", *args], capture_output=True, text=True, check=False)


def _manifest() -> dict[str, str]:
    files = sorted((REPO / "research").rglob("*.py")) + [REPO / "scripts" / "research.py"]
    return {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in files if p.is_file()}


def _write_launcher(root: Path, python: Path) -> Path:
    service = root / "service"
    if service.is_symlink():
        raise ValueError("Unsafe service directory")
    manifest = _manifest()
    launcher = service / "launcher.py"
    program = (
        "import hashlib,json,os,sys\n"
        f"manifest=json.loads({json.dumps(json.dumps(manifest))})\n"
        "for p,h in manifest.items():\n"
        " try:\n"
        '  with open(p,"rb") as f: actual=hashlib.sha256(f.read()).hexdigest()\n'
        ' except OSError: sys.exit("Source unavailable. Reinstall the study scheduler.")\n'
        ' if actual!=h: sys.exit("Source changed. Review it before running wind-trace refresh-schedule.")\n'
        f"os.chdir({str(REPO)!r})\n"
        f'os.execv({str(python)!r},[{str(python)!r},"-B",'
        f'{str(REPO / "scripts" / "research.py")!r},"wind-trace","tick","--directory",{str(root)!r}])\n'
    )
    compile(program, str(launcher), "exec")
    with tempfile.NamedTemporaryFile(mode="w", dir=service, delete=False) as f:
        f.write(program)
    os.replace(f.name, launcher)
    return launcher


def refresh(root: Path) -> dict:
    """Atomically adopt reviewed code for the next wake without killing a running job."""
    root = root.resolve()
    config = plistlib.loads(_owned(root).read_bytes())
    python = REPO / ".venv" / "bin" / "python"
    if config.get("ProgramArguments") != [str(python), "-B", str(root / "service" / "launcher.py")]:
        raise ValueError("Scheduler belongs to another checkout")
    _write_launcher(root, python)
    return {"refreshed": True, "label": LABEL}


def install(root: Path) -> dict:
    root = root.resolve()
    if sys.platform != "darwin":
        raise OSError("launchd is available only on macOS")
    if not root.is_dir():
        raise ValueError("Study directory does not exist")
    plist = _plist()
    if plist.exists() or plist.is_symlink():
        raise FileExistsError(f"Refusing to replace {plist}")
    if _run("print", f"gui/{os.getuid()}/{LABEL}").returncode == 0:
        raise FileExistsError("A launchd job with this label already exists")
    python = REPO / ".venv" / "bin" / "python"
    if not python.exists():
        raise FileNotFoundError(python)
    service = root / "service"
    service.mkdir(exist_ok=True)
    launcher = _write_launcher(root, python)
    config = {
        "Label": LABEL,
        "ProgramArguments": [str(python), "-B", str(launcher)],
        "WorkingDirectory": str(REPO),
        "RunAtLoad": True,
        "StartInterval": 3600,
        "StandardOutPath": str(service / "stdout.log"),
        "StandardErrorPath": str(service / "stderr.log"),
        "EnvironmentVariables": {"OPENBLAS_NUM_THREADS": "1", "OMP_NUM_THREADS": "1", "PYTHONUNBUFFERED": "1"},
    }
    data = plistlib.dumps(config)
    receipt = service / "launchd.json"
    receipt.write_text(json.dumps({"plist_sha256": hashlib.sha256(data).hexdigest(), "plist": str(plist)}))
    plist.parent.mkdir(parents=True, exist_ok=True)
    try:
        with plist.open("xb") as f:
            f.write(data)
        result = _run("bootstrap", f"gui/{os.getuid()}", str(plist))
        if result.returncode:
            raise OSError(f"launchctl bootstrap failed: {result.stderr.strip()}")
    except Exception:
        if plist.is_file() and hashlib.sha256(plist.read_bytes()).hexdigest() == hashlib.sha256(data).hexdigest():
            plist.unlink()
        raise
    return {"installed": True, "label": LABEL, "plist": str(plist)}


def _owned(root: Path) -> Path:
    receipt = root.resolve() / "service" / "launchd.json"
    if not receipt.is_file():
        raise ValueError("No study scheduler receipt")
    record = json.loads(receipt.read_text())
    plist = _plist()
    if record.get("plist") != str(plist) or plist.is_symlink() or not plist.is_file():
        raise ValueError("Study scheduler plist is missing or has changed")
    if hashlib.sha256(plist.read_bytes()).hexdigest() != record.get("plist_sha256"):
        raise ValueError("Study scheduler plist has changed")
    return plist


def remove(root: Path) -> dict:
    plist = _owned(root)
    data = plist.read_bytes()
    plist.unlink()  # A job can remove itself before bootout terminates its process.
    result = _run("bootout", f"gui/{os.getuid()}/{LABEL}")
    if result.returncode and _run("print", f"gui/{os.getuid()}/{LABEL}").returncode == 0:
        with plist.open("xb") as stream:
            stream.write(data)
        raise OSError(f"launchctl bootout failed: {result.stderr.strip()}")
    return {"removed": True, "label": LABEL}


def status(root: Path) -> dict:
    try:
        plist = _owned(root)
    except (ValueError, OSError):
        return {"installed": False, "loaded": False, "running": False, "label": LABEL}
    result = _run("print", f"gui/{os.getuid()}/{LABEL}")
    return {
        "installed": True,
        "loaded": result.returncode == 0,
        "running": result.returncode == 0 and any(line.strip().startswith("pid = ") for line in result.stdout.splitlines()),
        "label": LABEL,
        "plist": str(plist),
    }
