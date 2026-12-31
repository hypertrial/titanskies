"""Private July comparison for a locally pinned development build.

The supervisor owns the journal, launch policy, authenticated source handles,
role sessions and assignment pins. No worker receives another worker's output.
A diagnostic match never issues a grant or a scientific review decision.
"""

import re
from fractions import Fraction

FIELDS = ["temperature", "wind_speed", "station_level_pressure", "sea_level_pressure"]
MINUTE = "2026-07-01T00:00Z"
LOCATORS = [("26544", None), ("26346", 911), ("26544", 913)]
ROLES = ("operator", "verifier")


def require(ok):
    if not ok:
        raise ValueError("station_binding")


def tenths(raw, published):
    require(type(raw) is list and len(raw) == 4)
    pattern = r"-?[0-9]+(?:\.[0-9]+)?" if published else r"[0-9]+"
    require(all(type(v) is str and 0 < len(v) <= 32 and re.fullmatch(pattern, v) for v in raw))
    values = list(map(Fraction, raw))
    if published:
        scaled = [v * 10 for v in values]
    else:
        t, w, p, s = values
        scaled = [(t - 27315) / 10, w, p / 10, s / 10]
    require(all(v.denominator == 1 for v in scaled))
    return list(map(int, scaled))


def _four(values):
    return type(values) is list and len(values) == 4 and all(type(v) is int for v in values)


def validate(result):
    require(type(result) is dict and result.keys() == {"fields", "minute", "rows", "differences", "members"})
    require(result["minute"] == MINUTE and result["fields"] == FIELDS)
    members = result["members"]
    require(type(members) is list and len(members) == 2 and all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in members))
    rows = result["rows"]
    require(type(rows) is list and len(rows) == 3)
    for row, (station, subset) in zip(rows, LOCATORS, strict=True):
        require(type(row) is dict and row.keys() == {"raw", "tenths", "station", "subset"})
        require(row["station"] == station and type(row["subset"]) is type(subset) and row["subset"] == subset)
        require(_four(row["tenths"]) and row["tenths"] == tenths(row["raw"], subset is None))
    actual = result["differences"]
    require(type(actual) is list and len(actual) == 2 and all(map(_four, actual)))
    for i, delta in enumerate(actual, 1):
        require(delta == [a - b for a, b in zip(rows[0]["tenths"], rows[i]["tenths"], strict=True)])


def compare(left, right):
    from bettong.canonical import digest_of

    for payload in (left, right):
        validate(payload["map"])
    require(left["assignment"] == right["assignment"] and left["sources"] == right["sources"])
    require(left["role"] == "operator" and right["role"] == "verifier")
    for field in ("principal", "session", "reader"):
        require(left[field] != right[field])
    a, b = left["map"], right["map"]
    changed = [key for key in sorted(a) if a[key] != b[key]]
    return dict(
        schema="source412.station-diagnostic/1",
        assignment=left["assignment"],
        operator=digest_of(left),
        verifier=digest_of(right),
        differences=changed,
        agreed=not changed,
        accepted=False,
        diagnostic=a if not changed else None,
    )


class StationPreparation:
    """Trusted adapter. Use one live, externally authenticated channel at a time.

    The host supplies a read-only screened assignment, role-specific launchers,
    and opaque source descriptors. A member read journals exposure before the
    supervisor releases the corresponding handle to the restricted worker.
    """

    def __init__(self, *, journal, authorize, views, readers, sources, launch):
        from bettong.canonical import canonical_json_bytes, digest_of
        from bettong.reconcile_preparation import Preparation

        require(set(views) == set(readers) == set(ROLES) and len(set(readers.values())) == 2)
        require(set(sources) == {"hourly", "daily"})
        require(all(type(v) is str and re.fullmatch("[0-9a-f]{64}", v) for v in [*sources.values(), *readers.values()]))
        self.journal = journal
        self.views = views
        self.readers = readers
        self.sources = sources
        self.launch = launch
        self.authorize = authorize
        self.digest = digest_of
        self.encode = canonical_json_bytes

        def reconstruction(payload):
            valid = set(payload) == {"role", "principal", "assignment", "session", "grant", "view", "reader", "sources", "map"}
            if not valid or payload["reader"] != readers[payload["role"]] or payload["sources"] != sources:
                return False
            validate(payload["map"])
            return True

        def no_execution(*_):
            raise PermissionError("diagnostic_only")

        self.host = Preparation(
            journal=journal.transaction,
            authorize=authorize,
            view=views.__getitem__,
            read_member=lambda name: canonical_json_bytes({"source": name, "digest": sources[name]}),
            validate_reconstruction=reconstruction,
            compare=compare,
            freeze=no_execution,
        )

    def _recover(self, role):
        # The host serializes launches for the assignment. Rebuild only the
        # caller's own request under live authority, then ask the original
        # transition to recheck the seals and return its durable receipt.
        auth = self.authorize("commit", role, None)
        with self.journal.transaction() as tx:
            require(self.encode(auth) == self.encode(self.authorize("commit", role, None)))
            state = tx.load()
            require(state["assignment"] == auth["assignment"] and state["independence_lost"] is False)
            slot = state["roles"].get(role)
            if not slot or slot["commitment"] is None:
                return None
            payload = slot["commitment"]
            require(payload["role"] == role and payload["sources"] == self.sources and payload["reader"] == self.readers[role])
            require(all(payload[k] == auth[k] for k in ("principal", "session", "grant", "assignment", "view")))
            require(payload["view"] == self.digest(self.views[role]))
            request = self._request(auth, payload)
            key = self.digest([auth["case"], auth["principal"], "commit", auth["assignment"], "initial"])
            require(state["receipts"][key]["request"] == self.digest(request))
        return self.host.commit(role, request)

    @staticmethod
    def _request(auth, payload):
        return dict(
            schema="bettong.transition-request/1",
            case=auth["case"],
            operation="commit",
            subject=auth["assignment"],
            request_id="initial",
            expected_head=None,
            payload=payload,
        )

    def prepare(self, role):
        from bettong.canonical import loads_strict

        require(role in ROLES)
        saved = self._recover(role)
        if saved is not None:
            return saved
        view = self.host.assignment_view(role)
        handles = {name: self.host.member(role, name) for name in ("hourly", "daily")}
        before = self.authorize("reconstruct", role, None)
        require(before["view"] == self.digest(view) and before["assignment"] == view["assignment"])
        raw = self.launch(role, self.readers[role], handles)
        require(type(raw) is bytes and 0 < len(raw) <= 65536)
        require(self.encode(before) == self.encode(self.authorize("reconstruct", role, None)))
        result = loads_strict(raw)
        validate(result)
        auth = self.authorize("commit", role, None)
        require(all(auth[k] == before[k] for k in ("case", "assignment", "principal", "session", "view")))
        payload = {k: auth[k] for k in ("principal", "assignment", "session", "grant", "view")}
        payload.update(role=role, map=result, reader=self.readers[role], sources=self.sources)
        return self.host.commit(role, self._request(auth, payload))

    def comparison(self):
        return self.host.comparison()
