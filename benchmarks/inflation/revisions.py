"""How much do monthly prices and the quarterly results change after they are first published? Read from stored official files.

    ../econometrics/.venv/bin/python revisions.py DATA_DIR      # a copy that holds several releases (raw files and database)
"""

from __future__ import annotations

import csv
import io
import re
import sqlite3
import sys
from pathlib import Path

import pandas as pd

REFS = {"food": "CPIM.SE901", "alcohol_tobacco": "CPIM.SE902", "petrol": "CPIM.SE9072020000", "diesel": "CPIM.SE9072030001", "domestic_air": "CPIM.SE907303",
        "international_air": "CPIM.SE907304", "accommodation": "CPIM.SE9096", "electricity": "CPIM.SE904501", "gas": "CPIM.SE904502", "rents_stock": "CPIM.SE9041S"}  # fmt: skip
HEADLINE = {"gdp": "gdp.production.cv.sa.pct_qoq", "cpi": "cpi.index.nsa.all_groups", "unemployment": "hlfs.rate.unemployment.sa"}


def price_files(folder: Path) -> dict[str, dict[str, dict[str, float]]]:
    """{newest month in the file: {component: {month: level}}} from every raw file, whatever the adapter made of it."""
    conn = sqlite3.connect(f"file:{folder}/nzstats.db?mode=ro", uri=True)
    out = {}
    for url, path in conn.execute("SELECT url, path FROM raw_artifact WHERE url LIKE '%selected-price-indexes%.csv' ORDER BY id DESC"):
        file = next(folder.rglob(Path(path).name))
        held: dict[str, dict[str, float]] = {}
        for row in csv.reader(io.StringIO(file.read_bytes().decode("utf-8-sig"))):
            slug = next((s for s, r in REFS.items() if r == row[0]), None)
            if slug and row[2] not in ("", "NA"):
                month = re.sub(r"\.1$", ".10", row[1]).replace(".", "-")
                held.setdefault(slug, {})[month] = float(row[2])
        if held:
            out[max(held["food"])] = held
    return dict(sorted(out.items()))


def main(folder: str) -> int:
    files = price_files(Path(folder))
    print(len(files), "price files, newest months", ", ".join(files))
    for slug in REFS:
        first: dict[str, float] = {}
        pairs = changed = 0
        biggest, when = 0.0, ""
        for name, held in files.items():
            for month, value in held.get(slug, {}).items():
                if month in first:
                    pairs += 1
                    move = 100 * (value / first[month] - 1)
                    changed += abs(move) > 1e-9
                    if abs(move) > abs(biggest):
                        biggest, when = move, f"{month} in the {name} file"
                else:
                    first[month] = value
        print(f"  {slug:18} {pairs:6} comparisons with the first copy, {changed} changed", f"largest {biggest:+.2f}% ({when})" if changed else "")
    conn = sqlite3.connect(f"file:{folder}/nzstats.db?mode=ro", uri=True)
    for target, key in HEADLINE.items():
        path: dict[str, list[tuple[str, float]]] = {}
        for vintage, day in conn.execute("SELECT v.id, r.published_at FROM vintage v JOIN series s ON s.id = v.series_id JOIN release r ON r.id = v.release_id WHERE s.key = ? ORDER BY r.published_at, v.id", (key,)):
            for p, v in conn.execute("SELECT period, value FROM observation WHERE vintage_id = ?", (vintage,)):
                path.setdefault(p, []).append((day, v))
        starts = {d for h in path.values() for d, _ in h[:1]}
        # Only quarters that were new in some release: the oldest file already holds revised history.
        oldest = min(starts)
        moves = pd.Series({p: h[-1][1] - h[0][1] for p, h in path.items() if h[0][0] > oldest and len(h) > 1})
        print(f"{target}: {len({d for h in path.values() for d, _ in h})} releases, {len(moves)} quarters seen from their first release on,",
              f"mean absolute change {moves.abs().mean():.3f}, largest {moves.abs().max():.2f} ({moves.abs().idxmax()})" if len(moves) else "none")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
