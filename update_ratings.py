#!/usr/bin/env python3
"""
update_ratings.py — Fetch live BartTorvik D1 team ratings and write ./ratings.json.
Auto-detects the active NCAA basketball season year (e.g., Dec 2026 -> 2027 season).
Zero external dependencies (Python 3 standard library only).
"""
import json
import urllib.request
from datetime import datetime, timezone

OUT_FILE = "ratings.json"

# Normalize BartTorvik team names to ESPN shortDisplayName conventions
NAME_ALIASES = {
    "N.C. State": "NC State",
    "North Carolina St.": "NC State",
    "UNC": "North Carolina",
    "Miami FL": "Miami",
    "Pitt": "Pittsburgh",
    "Connecticut": "UConn",
    "Mississippi": "Ole Miss",
    "Appalachian St.": "Appalachian State",
    "Indiana St.": "Indiana State",
    "Georgia St.": "Georgia State",
    "Wichita St.": "Wichita State",
    "Michigan St.": "Michigan State",
    "Florida St.": "Florida State",
    "Murray St.": "Murray State",
    "Norfolk St.": "Norfolk State",
    "Utah St.": "Utah State",
    "East Tennessee St.": "ETSU",
    "North Carolina A&T": "NC A&T",
    "College of Charleston": "Charleston",
    "Florida Gulf Coast": "FGCU",
    "Illinois Chicago": "UIC",
    "Penn St.": "Penn State",
    "Ohio St.": "Ohio State",
    "Iowa St.": "Iowa State",
    "Kansas St.": "Kansas State",
    "Oklahoma St.": "Oklahoma State",
    "Mississippi St.": "Mississippi State",
    "San Diego St.": "San Diego State",
    "Boise St.": "Boise State",
    "Colorado St.": "Colorado State",
    "Arizona St.": "Arizona State",
    "Oregon St.": "Oregon State",
    "Washington St.": "Washington State",
    "Saint Mary's": "Saint Mary's",
    "St. John's": "St. John's",
}


def current_season_year():
    now = datetime.now(timezone.utc)
    return now.year + 1 if now.month >= 10 else now.year


def fetch_torvik(season_year):
    url = f"https://barttorvik.com/{season_year}_team_results.json"
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0 (compatible; HoopsDashboard/2.0)"},
    )
    with urllib.request.urlopen(req, timeout=25) as resp:
        return url, json.loads(resp.read().decode("utf-8"))


def main():
    season = current_season_year()
    existing = {}
    try:
        with open(OUT_FILE, "r", encoding="utf-8") as f:
            existing = json.load(f).get("teams", {})
    except FileNotFoundError:
        pass

    url, rows = fetch_torvik(season)
    teams = dict(existing)

    for idx, row in enumerate(rows, start=1):
        if not isinstance(row, list) or len(row) < 3:
            continue
        rank = int(row[0]) if str(row[0]).isdigit() else idx
        raw_name = str(row[1]).strip()
        name = NAME_ALIASES.get(raw_name, raw_name)

        prev = teams.get(name, {})
        teams[name] = {
            "net": prev.get("net", rank),
            "kp": prev.get("kp", rank),
            "tvk": rank,
            "sos": prev.get("sos", rank),
        }

    payload = {
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "season": season,
        "source": url,
        "teams": teams,
    }
    with open(OUT_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)

    print(f"Updated {len(teams)} D1 teams in {OUT_FILE} from {url}")


if __name__ == "__main__":
    main()
