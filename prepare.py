"""Build the shared PostgreSQL and BigQuery input from completed matches."""
import csv
from collections import deque
from pathlib import Path
from statistics import mean

data = Path(__file__).parent / "data"
with (data / "matches.csv").open() as source:
    matches = sorted(csv.DictReader(source), key=lambda r: r["match_id"])
assert len({r["match_id"] for r in matches}) == len(matches)
with (data / "features.csv").open("w", newline="") as output:
    writer = csv.writer(output)
    writer.writerow(["match_id","opponent","venue","gf","ga","season","win","recent_win","recent_gf","recent_ga"])
    history = deque(maxlen=5)
    for r in matches:
        day, opponent, venue, gf, ga = (r[k] for k in ("match_id","opponent","venue","gf","ga"))
        year = int(day[:4])
        if not history or year != previous_year:
            history.clear()
        win = int(int(gf) > int(ga))
        form = list(map(mean, zip(*history))) if history else [None]*3
        writer.writerow([day, opponent, venue, gf, ga, year, win, *form])
        history.append((win, int(gf), int(ga)))
        previous_year = year
