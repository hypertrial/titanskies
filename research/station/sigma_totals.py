"""One row per country and release. Collapse compatible repeated versions by target and minute."""

import csv
import sys
from pathlib import Path

import duckdb


def report(out, baseline):
    with (baseline / "country-results.csv").open() as f:
        areas = {a["country"]: a["name"] for a in csv.DictReader(f) if a["edition"] == "18" and int(a["hits"]) > 0}
    with duckdb.connect() as db:
        db.execute(
            """create temp table cases as from read_csv(?,header=true,all_varchar=true,
               types={'ed':'INTEGER','sid':'INTEGER','donor':'INTEGER','occurrence':'INTEGER',
                      'code':'INTEGER','primary_wind_hits':'INTEGER','statistic_wind_hits':'INTEGER'})""",
            [str(out / "cases.csv")],
        )
        db.execute("""create temp table keys as select ed,country,stamp,sid,
            bool_or(wind='match') wm, bool_or(wind='different') wd,
            bool_or(wind='match' and primary_wind_hits>0) wp,
            bool_or(wind='match' and statistic_wind_hits>1) ties,
            bool_or(occurrence=2 and code=9 and outcome='match') tm,
            bool_or(occurrence=1 and donor<>sid and outcome='match') pm,
            bool_or(occurrence=1 and donor<>sid and outcome='different') pd,
            bool_or(outcome='conflict') conflicts
           from cases where country is not null and sid>0 group by all""")
        if db.execute("select count(*) from keys where (wm and wd) or (wm and conflicts) or (pm and pd)").fetchone()[0]:
            raise ValueError("unresolved conflicting versions")
        with (out / "countries.csv").open("x") as f:
            writer = csv.writer(f)
            writer.writerow(
                "edition country name wind_pairs wind_misses primary_ties statistic_ties "
                "full_statistic_triples shifted_primary shifted_misses conflicts".split()
            )
            for ed in (18, 21):
                data = dict(
                    (row[0], row[1:])
                    for row in db.execute(
                        """select country,countif(wm),countif(wd),countif(wp),countif(ties),
                   countif(tm),countif(pm),countif(pd),countif(conflicts) from keys where ed=? group by country""",
                        [ed],
                    ).fetchall()
                )
                for country in sorted(set(data) | set(areas)):
                    writer.writerow([ed, country, areas.get(country, ""), *data.get(country, [0] * 8)])
        print(
            db.sql("""select ed,countif(wm),countif(wd),countif(wp),countif(ties),countif(tm),countif(pm),countif(pd),
               count(distinct sid) filter(wm), count(distinct stamp) filter(wm) from keys group by ed""").fetchall()
        )
        print(db.sql("""select count(*) from (select distinct sid,stamp from keys where wm)""").fetchall())


if __name__ == "__main__":
    report(*map(Path, sys.argv[1:]))
