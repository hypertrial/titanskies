#!/bin/bash
# One local replay after the current archive batch releases its lock. No network.
set -euo pipefail
W=${1:?world study directory}
X=${2:?release parquet root}
OUT=${3:?fresh output directory}
P=.venv/bin/python
"$P" - "$W" "$X" "$OUT" "${@:4}" <<'PY'
import fcntl, shutil, subprocess, sys
from pathlib import Path
w,x,out=map(Path,sys.argv[1:4])
with (w/"inputs/.sigma-collect.lock").open("rb") as lock:
    fcntl.flock(lock,fcntl.LOCK_EX)
    if out.exists() or not all((x/("part"+ed)).is_dir() for ed in ("18","21")):
        raise SystemExit("Check destination and retained projections.")
    if shutil.disk_usage(w).free<6*1024**3:
        raise SystemExit("Insufficient replay headroom.")
    if sys.argv[4:]:
        from research.station.sigma_progress import expected, reconcile
        names = expected(*sys.argv[4:])
        reconcile(w/"inputs", names)
    print("Containers at replay",len(list((w/"inputs").glob("*.bufr"))),flush=True)
    def run(name,*args):
        subprocess.run([sys.executable,"-m","research.station.sigma_"+name,*args],check=True)
    run("world",w/"inputs",w/"decoded-v2")
    run("compare",w,x,out)
    run("totals",out,"../titanskies-data/world-order")
    run("recheck",w,out)
    run("exceptions",out/"cases.csv",out/"exceptions.json")
    out=out.resolve()
    def verify(lines,header,prefix):
        if len(lines)<=header or (len(lines)-header)%2:
            raise SystemExit("Unexpected witness count")
        for i in range(header,len(lines),2000):
            batch=out/f"{prefix}{(i-header)//2000}.lean"
            batch.write_text("\n".join(lines[:header]+lines[i:i+2000])+"\n")
            subprocess.run(["lake","env","lean",str(batch)],cwd="lean",check=True)
        print(prefix,"Lean witnesses accepted",(len(lines)-header)//2,flush=True)
    verify((out/"Proof.lean").read_text().splitlines(),3,"Batch")
    if (w/"sequence.def").exists():
        run("stream",w,out,out/"Stream.lean")
        verify((out/"Stream.lean").read_text().splitlines(),2,"Packed")
    else:
        print("Independent bit replay skipped. Supply pinned descriptor tables.")
    if sys.argv[4:]:
        reconcile(w/"inputs", names)
PY
