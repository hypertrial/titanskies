"""Bounded NC000101 witness decoder; independent interpreter, shared pinned DX table.

This supports the frozen uncompressed message only; it is not a general BUFR reader.
"""
import csv
import hashlib
import json
import re
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / 'titanskies-data'
ARCHIVE = DATA / 'radius/raw/20260701.tar.gz'
TABLE = DATA / 'japan-20261221/messages/table.txt'
CSV = DATA / 'station-audit/packet.csv'
TSV = DATA / 'station-audit/packet.tsv'
PACKET = DATA / 'station-audit/packet.bin'
MEMBER = 'gdas.adpsfc.t00z.20260701.bufr'
OFFSET = 14617704
WANTED = {909: 57123, 911: 57125, 913: 57127}
PINS = {PACKET: '02b0e8e79c49b7f81d024af182130827395a05f6a989963b67d15c80a82739c9', ARCHIVE: '68400a59d58cd75ff60b91708130c235a4c2e8fa8d3535b3af81a7545fa5675b', TABLE: '4b151a985934f524f8bbf4b346fe9d6ac5c033089344606745cf56115d728966', CSV: '47ad52837d58508804c42278ca9874e46f5fd9fc33d3e4dfe1db0204dba44fe0', TSV: '6e27c0bd8b11cc73fd706b171ec787d7324a6bbf1010de425cb3070d0b52e245'}


def digest(path):
    h = hashlib.sha256()
    with path.open('rb') as f:
        while chunk := f.read(1024 * 1024):
            h.update(chunk)
    return h.hexdigest()


def dictionary(text):
    elements, sequences = {}, {}
    for line in text.splitlines():
        p = [v.strip() for v in line.split('|')]
        if len(p) >= 6 and re.fullmatch(r'-?\d+', p[2]) and re.fullmatch(r'-?\d+', p[3]) and re.fullmatch(r'\d+', p[4]):
            elements[p[1]] = (int(p[2]), int(p[3]), int(p[4]), p[5])
        elif len(p) == 4 and p[1] and p[2] and not re.fullmatch(r'[0-9A-Z]{6}', p[2]):
            sequences.setdefault(p[1], []).extend(p[2].split())
    return elements, sequences


def subset(raw, elements, sequences):
    if len(raw) < 3 or int.from_bytes(raw[:2], 'big') != len(raw):
        raise ValueError('invalid subset length')
    bit = 16
    found = {}
    def take(width):
        nonlocal bit
        if width < 0 or bit + width > len(raw) * 8:
            raise ValueError('subset overrun')
        value = 0
        for pos in range(bit, bit + width):
            value = (value << 1) | ((raw[pos // 8] >> (7 - pos % 8)) & 1)
        bit += width
        return value
    def walk(token, parent='', depth=0):
        if depth > 64:
            raise ValueError('dictionary recursion')
        fixed = re.fullmatch(r'"([^"\s]+)"(\d+)', token)
        if fixed:
            for _ in range(int(fixed[2])):
                walk(fixed[1], parent, depth + 1)
        elif token[0] in '<{(':
            if token[-1] != {'<':'>', '{':'}', '(':')'}[token[0]]:
                raise ValueError('invalid replication')
            count = take({'<':1, '{':8, '(':16}[token[0]])
            if count > 4096:
                raise ValueError('replication limit')
            for _ in range(count):
                walk(token[1:-1], parent, depth + 1)
        elif token in elements:
            scale, ref, width, unit = elements[token]
            value = take(width)
            if token in {'WMOB','WMOS','YEAR','MNTH','DAYS','HOUR','MINU','TMDB','WSPD','PRES','PMSL'}:
                if token in found:
                    raise ValueError('ambiguous field ' + token)
                found[token] = None if value == (1 << width) - 1 else (value + ref, scale, unit)
        elif token in sequences:
            for child in sequences[token]:
                walk(child, token, depth + 1)
        else:
            raise ValueError('unknown dictionary token ' + token)
    walk('NC000101')
    padding = take(8)
    if padding > 15 or bit + padding != len(raw) * 8 or take(padding) != 0:
        raise ValueError('invalid subset padding')
    return found


def decode_message(msg):
    if len(msg) < 24 or msg[:4] != b'BUFR' or int.from_bytes(msg[4:7], 'big') != len(msg) or msg[7] != 3 or msg[-4:] != b'7777' or msg[17] != 101:
        raise ValueError('invalid message')
    at = 8 + int.from_bytes(msg[8:11], 'big')
    if msg[15] & 128:
        at += int.from_bytes(msg[at:at+3], 'big')
    length = int.from_bytes(msg[at:at+3], 'big')
    end3 = at + length
    if length < 7 or end3 + 4 > len(msg) or msg[at+6] & 64 or bytes.fromhex('f333') not in msg[at+7:end3]:
        raise ValueError('unsupported descriptors')
    count = int.from_bytes(msg[at+4:at+6], 'big')
    end4 = end3 + int.from_bytes(msg[end3:end3+3], 'big')
    if end4 != len(msg) - 4:
        raise ValueError('invalid section 4')
    elements, sequences = dictionary(TABLE.read_text())
    pos = end3 + 4
    out = {}
    for i in range(1, count + 1):
        if pos + 2 > end4:
            raise ValueError('missing subset')
        n = int.from_bytes(msg[pos:pos+2], 'big')
        if n < 3 or pos + n > end4:
            raise ValueError('invalid subset bounds')
        if i in WANTED:
            out[i] = (subset(msg[pos:pos+n], elements, sequences), msg[pos:pos+n])
        pos += n
    if end4 - pos not in (0, 1) or set(out) != set(WANTED):
        raise ValueError('invalid subset termination')
    return out


def run():
    for path, pin in PINS.items():
        if digest(path) != pin:
            raise ValueError('input digest mismatch: ' + str(path))
    with tarfile.open(ARCHIVE, 'r:gz') as archive:
        members = [m for m in archive if m.name == MEMBER]
        if len(members) != 1 or not members[0].isfile() or members[0].size < OFFSET + 8:
            raise ValueError('invalid source member')
        f = archive.extractfile(members[0])
        f.seek(OFFSET)
        header = f.read(8)
        if len(header) != 8:
            raise ValueError('missing message')
        length = int.from_bytes(header[4:7], 'big')
        if length < 24 or length > 16_777_215:
            raise ValueError('message size')
        msg = header + f.read(length - 8)
    decoded = decode_message(msg)
    with CSV.open(newline='') as c, TSV.open(newline='') as t:
        records, locations = csv.reader(c), csv.reader(t, delimiter='\t')
        target = {}
        for row, (record, location) in enumerate(zip(records, locations, strict=True), 1):
            if row in WANTED.values():
                target[row] = (record, location)
    results = []
    fields = ('WMOB','WMOS','YEAR','MNTH','DAYS','HOUR','MINU','TMDB','WSPD','PRES','PMSL')
    for number, row in WANTED.items():
        values, source_bytes = decoded[number]
        expected = target[row][0]
        scales = (0,0,0,0,0,0,0,2,1,-1,-1)
        if any(values.get(k) is None or values[k][1] != scale for k, scale in zip(fields, scales, strict=True)):
            raise ValueError('missing field or unexpected scale')
        actual = [str(values[k][0] * (10 if scale == -1 else 1)) for k, scale in zip(fields, scales, strict=True)]
        loc = target[row][1]
        location_ok = len(loc) == 5 and loc[:3] == [MEMBER, str(OFFSET), str(number)] and loc[4] == '234'
        with PACKET.open('rb') as packet:
            packet.seek(int(loc[3]))
            packet_matches = packet.read(len(source_bytes)) == source_bytes
        results.append({'subset': number, 'retained_row': row, 'decoded': actual, 'retained': expected, 'location': loc, 'location_matches': location_ok, 'packet_bytes_match': packet_matches, 'field_mismatches': [{'field': k, 'decoded': a, 'retained': e} for k,a,e in zip(fields,actual,expected,strict=True) if a != e], 'metadata': {k: values[k] for k in fields}})
    return {'archive_sha256': PINS[ARCHIVE], 'dictionary_sha256': PINS[TABLE], 'message_sha256': hashlib.sha256(msg).hexdigest(), 'message_offset': OFFSET, 'rows': results, 'scope': 'three selected subsets only; shared pinned DX dictionary; no population completeness claim'}

if __name__ == '__main__':
    result = run()
    print(json.dumps(result, indent=2))
    if any(r['field_mismatches'] or not r['location_matches'] or not r['packet_bytes_match'] for r in result['rows']):
        raise SystemExit(1)
