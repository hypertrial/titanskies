from match import Path, download, json, radar, subset

for p in sorted(Path("matches").glob("*.err")):
    if p.with_suffix(".json").exists():
        continue
    t = p.stem
    d = json.loads(p.read_text())
    rows = d["rows"]
    errors = {}
    for key, k in [
        ("radar", "RadarOnly_QPE_01H"),
        ("forcing", "forcing"),
        ("pass1", "MultiSensor_QPE_01H_Pass1"),
        ("quality", "RadarAccumulationQualityIndex_01H"),
        ("pass2", "MultiSensor_QPE_01H_Pass2"),
    ]:
        if key != "radar" and not any(r.get("hit", False) for r in rows):
            break
        try:
            if key == "forcing":
                d["sources"][key] = subset(t, rows)
            else:
                path, d["sources"][key] = download(t, k)
                radar(path, t, rows, key)
        except Exception as e:
            errors[key] = str(e)
    d["error"] = str(errors) if errors else None
    target = p if any(k != "pass2" for k in errors) else p.with_suffix(".json")
    tmp = p.with_suffix(".recheck")
    tmp.write_text(json.dumps(d))
    tmp.replace(target)
    print(t, errors, rows[0], flush=True)
