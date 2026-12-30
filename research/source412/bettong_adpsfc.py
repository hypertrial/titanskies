"""Bounded independent NC000101 bit decoding, frozen July 1 sample only.

Uses bettong_bufr's independent DX interpreter and the pinned DX text extracted
from the NCEP dictionary. No NCEPLIBS or previously decoded output is used.
Not a general BUFR decoder; compressed, other descriptors and editions fail.
"""

import hashlib
import json
import re
import tarfile
import time
from dataclasses import dataclass
from pathlib import Path

import bettong_bufr as bits

ROOT = Path(__file__).resolve().parents[3]
ARCHIVE = ROOT / "titanskies-data/radius/raw/20260701.tar.gz"
TABLE = ROOT / "titanskies-data/japan-20261221/messages/table.txt"
MEMBER = "gdas.adpsfc.t00z.20260701.bufr"
ARCHIVE_SHA = "68400a59d58cd75ff60b91708130c235a4c2e8fa8d3535b3af81a7545fa5675b"
TABLE_SHA = "4b151a985934f524f8bbf4b346fe9d6ac5c033089344606745cf56115d728966"
MESSAGE_SHA = "3363e0fb82c934f0432efa5cfc4b31fa29468b89dfd703f6bc496eab12ffb615"
OFFSET = 14617704
FIELDS = ("WMOB", "WMOS", "YEAR", "MNTH", "DAYS", "HOUR", "MINU", "TMDB", "WSPD", "PRES", "PMSL")
SPEC = (
    (0, 0, "NUMERIC"),
    (0, 0, "NUMERIC"),
    (0, 0, "YEAR"),
    (0, 0, "MONTH"),
    (0, 0, "DAY"),
    (0, 0, "HOUR"),
    (0, 0, "MINUTES"),
    (2, 0, "DEGREES KELVIN"),
    (1, 0, "METERS/SECOND"),
    (-1, 0, "PASCALS"),
    (-1, 0, "PASCALS"),
)


def decode_subset(raw, elements, sequences):
    if len(raw) < 3 or int.from_bytes(raw[:2], "big") != len(raw):
        raise ValueError("invalid subset length")
    encoded = int.from_bytes(raw, "big")
    bit = 16
    occurrences = []
    pairs = []
    pending = []
    wanted = set(FIELDS) | {"TPMI", "TPHR", "TOPC", "BORG", "BUHD", "SEQNUM"}

    def take(n):
        nonlocal bit
        if n < 0 or bit + n > len(raw) * 8:
            raise ValueError("subset overrun")
        bit += n
        return (encoded >> (len(raw) * 8 - bit)) & ((1 << n) - 1)

    def walk(token, parent="", depth=0):
        if depth > 64:
            raise ValueError("dictionary recursion")
        fixed = re.fullmatch(r'"([^"\s]+)"(\d+)', token)
        if fixed:
            for _ in range(int(fixed[2])):
                walk(fixed[1], parent, depth + 1)
        elif token[0] in "<{(":
            if token[-1] != {"<": ">", "{": "}", "(": ")"}[token[0]]:
                raise ValueError("replication")
            count = take({"<": 1, "{": 8, "(": 16}[token[0]])
            if count > 4096:
                raise ValueError("replication cap")
            for _ in range(count):
                walk(token[1:-1], parent, depth + 1)
        elif token in elements:
            scale, ref, width, unit = elements[token]
            rawval = take(width)
            if token not in wanted:
                return
            missing = rawval == (1 << width) - 1
            if missing:
                value = None
            elif unit == "CCITT IA5":
                if width % 8:
                    raise ValueError("invalid text width")
                value = rawval.to_bytes(width // 8, "big").decode("ascii", "strict").rstrip(" ")
            else:
                value = rawval + ref
            item = {"name": token, "parent": parent, "value": value, "scale": scale, "unit": unit}
            occurrences.append(item)
            if parent == "BSYPCP2" and token == "TPHR":
                pending.append(value)
            if parent == "BSYPCP2" and token == "TOPC":
                if not pending:
                    raise ValueError("unpaired precipitation")
                pairs.append({"hours": pending.pop(0), "tenths": value})
        elif token in sequences:
            for child in sequences[token]:
                walk(child, token, depth + 1)
        else:
            raise ValueError("unsupported dictionary token " + token)

    walk("NC000101")
    # A time period can also occur in an extrema or weather sequence.
    # Prove every emitted amount used the immediately applicable period.
    latest = None
    chronological = []
    for item in occurrences:
        if item["name"] == "TPHR":
            latest = item["value"]
        elif item["name"] == "TOPC":
            chronological.append({"hours": latest, "tenths": item["value"]})
            latest = None
    if chronological != pairs or len(pairs) > 30:
        raise ValueError("ambiguous precipitation period")
    pad = take(8)
    if pad > 15 or bit + pad != len(raw) * 8 or take(pad) != 0 or pending:
        raise ValueError("invalid padding or precipitation pairs")
    return occurrences, pairs


@dataclass(frozen=True)
class _DescriptorProgram:
    dictionary_sha256: str
    operations: tuple
    fast_operations: tuple


def compile_phase(table):
    """Compile an immutable plan for one authenticated phase, with no global cache."""
    if hashlib.sha256(table.encode()).hexdigest() != TABLE_SHA:
        raise ValueError("dictionary digest mismatch")
    elements, sequences = _validated_dictionary(table)
    wanted = set(FIELDS) | {"TPMI", "TPHR", "TOPC", "BORG", "BUHD", "SEQNUM"}

    def compile_token(token, parent="", depth=0):
        if depth > 64:
            raise ValueError("dictionary recursion")
        fixed = re.fullmatch(r'"([^"\s]+)"(\d+)', token)
        if fixed:
            count = int(fixed[2])
            if count > 4096:
                raise ValueError("replication cap")
            return ("fixed", count, compile_token(fixed[1], parent, depth + 1))
        if token[0] in "<{(":
            if token[-1] != {"<": ">", "{": "}", "(": ")"}[token[0]]:
                raise ValueError("replication")
            return ("repeat", {"<": 1, "{": 8, "(": 16}[token[0]], compile_token(token[1:-1], parent, depth + 1))
        if token in elements:
            scale, ref, width, unit = elements[token]
            return ("field", token, parent, scale, ref, width, unit, token in wanted)
        if token in sequences:
            return ("sequence", tuple(compile_token(child, token, depth + 1) for child in sequences[token]))
        raise ValueError("unsupported dictionary token " + token)

    operations = compile_token("NC000101")

    def flatten(op):
        kind = op[0]
        if kind == "sequence":
            children = (item for child in op[1] for item in flatten(child))
        elif kind == "fixed":
            return (("fixed", op[1], flatten(op[2])),)
        elif kind == "repeat":
            return (("repeat", op[1], flatten(op[2])),)
        elif not op[7]:
            if op[5] < 0:
                raise ValueError("invalid field width")
            return (("skip", op[5]),)
        else:
            return (op,)
        result = []
        for item in children:
            if item[0] == "skip" and result and result[-1][0] == "skip":
                result[-1] = ("skip", result[-1][1] + item[1])
            else:
                result.append(item)
        return tuple(result)

    return _DescriptorProgram(TABLE_SHA, operations, flatten(operations))


def _decode_compiled(raw, program, deadline):
    if not isinstance(program, _DescriptorProgram) or program.dictionary_sha256 != TABLE_SHA:
        raise ValueError("invalid program")
    if deadline is None or not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    if len(raw) < 3 or int.from_bytes(raw[:2], "big") != len(raw):
        raise ValueError("invalid subset length")
    encoded = int.from_bytes(raw, "big")
    total = len(raw) * 8
    bit = 16
    occurrences = []
    pairs = []
    pending = []

    def take(width, read=True):
        nonlocal bit
        if width < 0 or bit + width > total:
            raise ValueError("subset overrun")
        bit += width
        return ((encoded >> (total - bit)) & ((1 << width) - 1)) if read else None

    def run(op, depth=0):
        if depth > 64:
            raise ValueError("dictionary recursion")
        kind = op[0]
        if kind == "sequence":
            for child in op[1]:
                run(child, depth + 1)
        elif kind in ("fixed", "repeat"):
            count = op[1] if kind == "fixed" else take(op[1])
            if count > 4096:
                raise ValueError("replication cap")
            for _ in range(count):
                if not time.monotonic() < deadline:
                    raise TimeoutError("deadline")
                run(op[2], depth + 1)
        elif kind == "field":
            _, name, parent, scale, ref, width, unit, wanted = op
            rawval = take(width, wanted)
            if not wanted:
                return
            if rawval == (1 << width) - 1:
                value = None
            elif unit == "CCITT IA5":
                if width % 8:
                    raise ValueError("invalid text width")
                value = rawval.to_bytes(width // 8, "big").decode("ascii", "strict").rstrip(" ")
            else:
                value = rawval + ref
            occurrences.append({"name": name, "parent": parent, "value": value, "scale": scale, "unit": unit})
            if parent == "BSYPCP2" and name == "TPHR":
                pending.append(value)
            if parent == "BSYPCP2" and name == "TOPC":
                if not pending:
                    raise ValueError("unpaired precipitation")
                pairs.append({"hours": pending.pop(0), "tenths": value})
        else:
            raise ValueError("invalid operation")

    run(program.operations)
    latest = None
    chronological = []
    for item in occurrences:
        if item["name"] == "TPHR":
            latest = item["value"]
        elif item["name"] == "TOPC":
            chronological.append({"hours": latest, "tenths": item["value"]})
            latest = None
    if chronological != pairs or len(pairs) > 30:
        raise ValueError("ambiguous precipitation period")
    pad = take(8)
    if pad > 15 or bit + pad != total or take(pad) != 0 or pending:
        raise ValueError("invalid padding or precipitation pairs")
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    return occurrences, pairs



def _decode_fast(raw, program, deadline, compact=False):
    """Execute flattened pinned descriptors; the reference interpreter remains separate."""
    if not isinstance(program, _DescriptorProgram) or program.dictionary_sha256 != TABLE_SHA:
        raise ValueError("invalid program")
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    if len(raw) < 3 or int.from_bytes(raw[:2], "big") != len(raw):
        raise ValueError("invalid subset length")
    encoded = int.from_bytes(raw, "big")
    total = len(raw) * 8
    bit = 16
    occurrences = []
    pairs = []
    pending = []
    chronological = []
    latest = None
    values = {}
    duplicates = set()
    wind_count = 0
    wind_value = None

    def run(ops):
        nonlocal bit, latest, wind_count, wind_value
        for op in ops:
            kind = op[0]
            if kind == "skip":
                bit += op[1]
                if bit > total:
                    raise ValueError("subset overrun")
            elif kind in ("repeat", "fixed"):
                if kind == "repeat":
                    width = op[1]
                    bit += width
                    if bit > total:
                        raise ValueError("subset overrun")
                    count = (encoded >> (total - bit)) & ((1 << width) - 1)
                else:
                    count = op[1]
                if count > 4096:
                    raise ValueError("replication cap")
                for _ in range(count):
                    if not time.monotonic() < deadline:
                        raise TimeoutError("deadline")
                    run(op[2])
            else:
                _, name, parent, scale, ref, width, unit, _ = op
                bit += width
                if width < 0 or bit > total:
                    raise ValueError("subset overrun")
                rawval = (encoded >> (total - bit)) & ((1 << width) - 1)
                if rawval == (1 << width) - 1:
                    value = None
                elif unit == "CCITT IA5":
                    if width % 8:
                        raise ValueError("invalid text width")
                    value = rawval.to_bytes(width // 8, "big").decode("ascii", "strict").rstrip(" ")
                else:
                    value = rawval + ref
                if compact:
                    if name in FIELDS or name in ("BORG", "BUHD", "SEQNUM"):
                        if name in values:
                            duplicates.add(name)
                        else:
                            values[name] = value
                    if name == "TPMI" and parent == "BSYWND1":
                        wind_count += 1
                        wind_value = value
                else:
                    occurrences.append({"name": name, "parent": parent, "value": value, "scale": scale, "unit": unit})
                if name == "TPHR":
                    latest = value
                    if parent == "BSYPCP2":
                        pending.append(value)
                elif name == "TOPC":
                    chronological.append((latest, value) if compact else {"hours": latest, "tenths": value})
                    latest = None
                    if parent == "BSYPCP2":
                        if not pending:
                            raise ValueError("unpaired precipitation")
                        hours = pending.pop(0)
                        pairs.append((hours, value) if compact else {"hours": hours, "tenths": value})

    run(program.fast_operations)
    if chronological != pairs or len(pairs) > 30:
        raise ValueError("ambiguous precipitation period")
    if bit + 8 > total:
        raise ValueError("subset overrun")
    bit += 8
    pad = (encoded >> (total - bit)) & 255
    if pad > 15 or bit + pad != total or (encoded & ((1 << pad) - 1)) != 0 or pending:
        raise ValueError("invalid padding or precipitation pairs")
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    if compact:
        return values, duplicates, pairs, wind_count, wind_value
    return occurrences, pairs


def _validated_dictionary(table):
    elems, seq = bits.dictionary(table)
    for key, spec in zip(FIELDS, SPEC, strict=True):
        if key not in elems or (elems[key][0], elems[key][1], elems[key][3]) != spec:
            raise ValueError("dictionary field mismatch: " + key)
    return elems, seq


def iter_decode(msg, table):
    """Original dictionary interpreter, retained as an independent comparison."""
    yield from _decode(msg, table, None, None)


def compiled_messages(messages, table, deadline):
    """Build the program here so callers cannot substitute a different instruction tree."""
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    program = compile_phase(table)
    for index, (offset, msg) in enumerate(messages, 1):
        for record in _decode(msg, table, program, deadline, fast=True):
            yield index, offset, record
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")


def compact_messages(messages, table, deadline):
    """Decode the weather projection without allocating full evidence records."""
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    program = None
    for index, (offset, msg) in enumerate(messages, 1):
        if program is None:
            program = compile_phase(table)
        for record in _decode(msg, table, program, deadline, fast=True, compact=True):
            yield index, offset, record
    if not time.monotonic() < deadline:
        raise TimeoutError("deadline")


def _decode(msg, table, program, deadline, fast=False, compact=False):
    if (
        len(msg) < 24
        or msg[:4] != b"BUFR"
        or int.from_bytes(msg[4:7], "big") != len(msg)
        or msg[7] != 3
        or msg[-4:] != b"7777"
        or msg[17] != 101
    ):
        raise ValueError("unsupported message")
    if hashlib.sha256(table.encode()).hexdigest() != TABLE_SHA:
        raise ValueError("dictionary digest mismatch")
    at = 8

    def section(pos):
        if pos + 3 > len(msg) - 4:
            raise ValueError("truncated section")
        size = int.from_bytes(msg[pos : pos + 3], "big")
        if size < 4 or pos + size > len(msg) - 4:
            raise ValueError("invalid section")
        return pos + size

    s3 = section(at)
    if s3 < 26 or msg[16] != 0:
        raise ValueError("unexpected identification section")
    if msg[15] & 128:
        s3 = section(s3)
    s4 = section(s3)
    if s4 - s3 < 7 or msg[s3 + 6] & 64:
        raise ValueError("unsupported section 3")
    enddesc = s4
    if (s4 - s3 - 7) % 2:
        if msg[s4 - 1] != 0:
            raise ValueError("invalid section 3 padding")
        enddesc -= 1
    descriptors = [msg[i : i + 2] for i in range(s3 + 7, enddesc, 2)]
    if descriptors != [bytes.fromhex(x) for x in ("3f00", "f333", "4200", "1f01", "8601", "3fff")]:
        raise ValueError("unsupported descriptor template")
    limit = section(s4)
    if limit != len(msg) - 4:
        raise ValueError("invalid section 4")
    count = int.from_bytes(msg[s3 + 4 : s3 + 6], "big")
    if not count:
        raise ValueError("empty weather message")
    if program is None:
        elems, seq = _validated_dictionary(table)
    pos = s4 + 4
    for number in range(1, count + 1):
        if pos + 2 > limit:
            raise ValueError("missing subset")
        n = int.from_bytes(msg[pos : pos + 2], "big")
        if n < 3 or pos + n > limit:
            raise ValueError("invalid subset length")
        if deadline is not None and not time.monotonic() < deadline:
            raise TimeoutError("deadline")
        if compact:
            values, duplicates, pairs, wind_count, wind_value = _decode_fast(msg[pos : pos + n], program, deadline, compact=True)
            if not set(FIELDS).issubset(values):
                raise ValueError("missing field descriptor")
            if wind_count != 1:
                raise ValueError("ambiguous wind period")
            yield number, values, duplicates, pairs, None if wind_value is None else wind_value + 2048
            pos += n
            continue
        if program is None:
            occurrences, pairs = decode_subset(msg[pos : pos + n], elems, seq)
        else:
            decoder = _decode_fast if fast else _decode_compiled
            occurrences, pairs = decoder(msg[pos : pos + n], program, deadline)
        fields = {}
        for item in occurrences:
            if item["name"] in FIELDS:
                fields.setdefault(item["name"], []).append(item)
        if set(fields) != set(FIELDS):
            raise ValueError("missing field descriptor")
        wind = [item for item in occurrences if item["name"] == "TPMI" and item["parent"] == "BSYWND1"]
        if len(wind) != 1:
            raise ValueError("ambiguous wind period")
        yield {
            "subset": number,
            "subset_sha256": hashlib.sha256(msg[pos : pos + n]).hexdigest(),
            "fields": fields,
            "occurrences": occurrences,
            "precipitation": pairs,
            "wind_period_raw": None if wind[0]["value"] is None else wind[0]["value"] + 2048,
        }
        pos += n
    if deadline is not None and not time.monotonic() < deadline:
        raise TimeoutError("deadline")
    if limit - pos not in (0, 1) or (limit - pos == 1 and msg[pos] != 0):
        raise ValueError("invalid section termination")


def decode(msg, wanted, table):
    if not wanted or len(wanted) > 32 or any(not isinstance(i, int) or isinstance(i, bool) or i < 1 for i in wanted):
        raise ValueError("invalid requested subsets")
    results = [row for row in iter_decode(msg, table) if row["subset"] in wanted]
    if len(results) != len(wanted):
        raise ValueError("subset missing")
    return results


def main():
    if bits.digest(ARCHIVE) != ARCHIVE_SHA or bits.digest(TABLE) != TABLE_SHA:
        raise ValueError("input digest mismatch")
    with tarfile.open(ARCHIVE, "r:gz") as ar:
        members = [m for m in ar if m.name == MEMBER]
        if len(members) != 1 or not members[0].isfile() or members[0].size < OFFSET + 8:
            raise ValueError("invalid member")
        stream = ar.extractfile(members[0])
        stream.seek(OFFSET)
        head = stream.read(8)
        if len(head) != 8:
            raise ValueError("missing message")
        length = int.from_bytes(head[4:7], "big")
        if length < 24 or length > 16_777_215 or OFFSET + length > members[0].size:
            raise ValueError("message length")
        msg = head + stream.read(length - 8)
    if hashlib.sha256(msg).hexdigest() != MESSAGE_SHA:
        raise ValueError("message digest mismatch")
    records = decode(msg, {909, 911, 913}, TABLE.read_text())
    print(
        json.dumps(
            {
                "member": MEMBER,
                "message_offset": OFFSET,
                "message_sha256": MESSAGE_SHA,
                "dictionary_sha256": TABLE_SHA,
                "records": records,
                "scope": "Selected subsets using a shared pinned dictionary for uncompressed edition 3 NC000101.",
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
