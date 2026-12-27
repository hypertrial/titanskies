"""Reconcile frozen weather projection against bounded NCEPLIBS decoding."""
import argparse
import hashlib
import json
import re
import resource
import shutil
import subprocess
import tarfile
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / 'titanskies-data'
WORK = ROOT / 'output/bettong-412-02/weather'
DECODER = WORK / 'decoder'
REPLAY = DATA / 'radius/replay.log'
REPLAY_SHA = '065b03c280e9820b0023c3a710000bcdc7db8d458f7a2070020ed88229cd7dbd'
MAX_MEMBER = 100_000_000
MAX_MISMATCH_BYTES = 40_000_000


def sha(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def inventory():
    if sha(REPLAY) != REPLAY_SHA:
        raise ValueError('replay manifest mismatch')
    rows = [line.split() for line in REPLAY.read_text().splitlines()]
    if len(rows) != 266 or any(len(r) != 4 or not re.fullmatch(r'2026\d{4}',r[0]) for r in rows) or len({r[0] for r in rows}) != 266:
        raise ValueError('invalid inventory')
    return {r[0]: r[1:] for r in rows}


def compare(day):
    start = time.monotonic()
    days = inventory()
    if day not in days:
        raise ValueError('day not pinned')
    cycles, pin, witness = days[day]
    archive = DATA / 'radius/raw' / (day + '.tar.gz')
    if sha(archive) != pin:
        raise ValueError('archive mismatch')
    projection = DATA / 'source412-v2/weather' / (day + '.psv')
    receipt = projection.with_suffix('.sha256').read_text().split()
    reader = DATA / 'source412-v2/weather-reader'
    fingerprint = hashlib.sha256(reader.read_bytes() + pin.encode() + witness.encode()).hexdigest()
    if len(receipt) != 2 or receipt != [fingerprint, sha(projection)]:
        raise ValueError('projection receipt mismatch')
    decoder_pin = sha(DECODER)
    prefix_hash = hashlib.sha256()
    mismatches = 0
    rows = 0
    WORK.mkdir(parents=True, exist_ok=True)
    mismatch_path = WORK / (day + '-mismatches.jsonl')
    counts = {}
    with tempfile.TemporaryDirectory(prefix='weather-', dir=WORK) as tmp, tarfile.open(archive, 'r:gz') as ar, projection.open('rb') as expected, mismatch_path.open('w') as bad:
        members = [m for m in ar if m.name.startswith('gdas.adpsfc.') and m.name.endswith('.bufr')]
        wanted = [f'gdas.adpsfc.t{c}z.{day}.bufr' for c in ('00','06','12','18') if (day,c)!=('20260901','18')]
        if sorted(m.name for m in members) != wanted or len(members) != int(cycles) or any(not m.isfile() or m.size > MAX_MEMBER for m in members):
            raise ValueError('cycle inventory mismatch')
        for name in wanted:
            member = next(m for m in members if m.name == name)
            path = Path(tmp) / 'cycle.bufr'
            with ar.extractfile(member) as source, path.open('wb') as dest:
                shutil.copyfileobj(source, dest, 1024 * 1024)
            if path.stat().st_size != member.size:
                raise ValueError('truncated source')
            errpath = Path(tmp) / 'decoder.stderr'
            outputpath = Path(tmp) / 'decoder.out'
            def child_limits():
                resource.setrlimit(resource.RLIMIT_FSIZE, (8_000_000, 8_000_000))
            # The child completes before the parent compares output, keeping CPU use serial.
            with outputpath.open('wb') as output, errpath.open('wb') as errfile:
                proc = subprocess.run([str(DECODER), str(path)], stdout=output, stderr=errfile, preexec_fn=child_limits)
            stderr = errpath.read_bytes()
            if proc.returncode != 0 or len(stderr) > 65536:
                raise ValueError('decoder failed: ' + stderr[:1000].decode('ascii','replace'))
            count = 0
            with outputpath.open('rb') as output:
                for actual in output:
                    if len(actual) > 65536:
                        raise ValueError('oversized decoder line')
                    original = expected.readline(65537)
                    if len(original) > 65536:
                        raise ValueError('oversized projection line')
                    if b'|' not in actual or not actual.endswith(b'\n'):
                        raise ValueError('malformed decoder output')
                    prefix_hash.update(actual.split(b'|', 1)[0] + b'\n')
                    rows += 1; count += 1
                    if actual != original:
                        mismatches += 1
                        record = {'cycle': name, 'cycle_row': count, 'global_row': rows, 'decoded': actual.decode('ascii','backslashreplace').rstrip('\n'), 'retained': original.decode('ascii','backslashreplace').rstrip('\n')}
                        bad.write(json.dumps(record, separators=(',', ':')) + '\n')
                        if bad.tell() > MAX_MISMATCH_BYTES:
                            raise ValueError('mismatch evidence limit exceeded')
            outputpath.unlink()
            errpath.unlink()
            path.unlink()
            counts[name] = count
        if expected.read(1):
            raise ValueError('unmatched trailing projection')
    peak_parent = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    peak_child = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    if peak_parent + peak_child >= 1_000_000_000:
        raise ValueError('conservative RSS bound exceeded')
    if prefix_hash.hexdigest() != witness:
        raise ValueError('independent prefix witness mismatch')
    if sha(archive) != pin or sha(projection) != receipt[1] or sha(DECODER) != decoder_pin:
        raise ValueError('input changed during comparison')
    return {'day': day, 'archive_sha256': pin, 'projection_sha256': receipt[1], 'decoder_sha256': decoder_pin, 'prefix_sha256': prefix_hash.hexdigest(), 'conservative_rss_bytes': peak_parent + peak_child, 'cycles': counts, 'rows': rows, 'mismatches': mismatches, 'seconds': time.monotonic()-start}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('day', nargs='+')
    args = parser.parse_args()
    for day in args.day:
        result = compare(day)
        target = WORK / (day + '-result.json')
        target.write_text(json.dumps(result, indent=2) + '\n')
        print(json.dumps(result), flush=True)
        if result['mismatches']:
            raise SystemExit(1)

if __name__ == '__main__':
    main()
