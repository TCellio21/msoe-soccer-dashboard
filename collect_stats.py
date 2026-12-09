"""Refresh the two dashboard seasons from MSOE Athletics (requires requests and beautifulsoup4)."""
import csv
import json
from datetime import datetime
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup

ROOT = Path(__file__).parent / "data"
BASE = "https://msoeraiders.com"
session = requests.Session()


def page(url):
    response = session.get(url, timeout=30)
    response.raise_for_status()
    return BeautifulSoup(response.content, "html.parser")


def day(row):
    return datetime.strptime(row.td.get_text(strip=True), "%m/%d/%Y").date().isoformat()


def collect(year, ledger):
    source = f"{BASE}/sports/mens-soccer/stats/{year}"
    soup = page(source)
    players = []
    for row in soup.select("#individual-overall-offensive tbody tr"):
        name = row.select_one("a[data-player-id]")
        if name:
            player = {"Player": name.get_text(strip=True)}
            for label, field in {"GP":"Games", "GS":"Starts", "MIN":"Minutes", "G":"Goals",
                                 "A":"Assists", "PTS":"Points", "SH":"Shots", "SOG":"On target"}.items():
                player[field] = int(row.select_one(f'[data-label="{label}"]').get_text(strip=True))
            players.append(player)
    matches = {}
    for row in soup.select("#game-comparison tbody tr"):
        key = day(row)
        stats = {}
        for label, field in {"G":"Goals", "Shots":"Shots", "On Goal":"On target", "Corners":"Corners",
                             "YC":"Yellow cards", "RC":"Red cards"}.items():
            stats[field] = list(map(int, row.select_one(f'[data-label="{label}"]').get_text(strip=True).split("/")))
        if stats["Goals"] != ledger[key]:
            raise ValueError(f"Score mismatch on {key}")
        box_url = urljoin(BASE, row.a["href"])
        try:
            box = page(box_url)
        except requests.HTTPError as exc:
            if exc.response.status_code != 404:
                raise
            box = BeautifulSoup("", "html.parser")
        heading = box.find("th", string=lambda s: s and s.strip()=="Fouls")
        if heading:
            values = {}
            for team in heading.parent.find_next_siblings("tr", limit=2):
                cells = team.find_all("td")
                values[cells[0].get_text(strip=True)] = int(cells[-1].get_text(strip=True))
            ours = next((k for k in values if k.upper().startswith("MSOE")), None)
            if ours and len(values)==2:
                stats["Fouls"] = [values.pop(ours), next(iter(values.values()))]
        matches[key] = {"stats":stats, "source":box_url}
    for row in soup.select("#game-results tbody tr"):
        cell = row.select_one('[data-label="Goals Scored [Assist]"]')
        matches[day(row)]["scoring"] = list(cell.stripped_strings)
    if set(matches) != set(ledger) or not players:
        raise ValueError(f"Incomplete season {year}")
    foul_row = soup.find("span", string="Fouls").find_parent("tr")
    fouls = [int(td.get_text(strip=True)) for td in foul_row.select("td[headers]")]
    return {"season_fouls":fouls, "source":source, "players":players, "matches":matches}


if __name__ == "__main__":
    with (ROOT/"matches.csv").open() as f:
        rows = list(csv.DictReader(f))
    years = sorted({r["match_id"][:4] for r in rows})[-2:]
    snapshot = {y:collect(y, {r["match_id"]:[int(r["gf"]),int(r["ga"])] for r in rows
                              if r["match_id"].startswith(y)}) for y in years}
    out = ROOT/"statistics.json"
    temp = out.with_suffix(".tmp")
    temp.write_text(json.dumps(snapshot, indent=2)+"\n")
    temp.replace(out)
