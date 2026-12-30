#!/usr/bin/env python3
"""
update_data.py — Self-sufficient data updater for the NCAA Basketball Dashboard.
Zero external dependencies (Python 3 standard library only).

What it updates:
  1. ratings.json   — Live daily NET, KenPom (POM), BartTorvik (T-Rank), BPI, SOR, WAB
                      scraped from Warren Nolan's Compare Rankings table, supplemented
                      with BartTorvik's live JSON for SOS and backup T-Rank.
  2. schedules.json — Full-season schedules for NC State (152), Charlotte (2429),
                      configured rivals, and (on Mondays, first run, or --full)
                      every scheduled opponent of NC State & Charlotte, paced politely
                      at 1.1s/request with automatic ESPN endpoint fallback.
  3. trackers.json  — Unified 5-storyline tracker payload (2 NCSU + 3 CLT), including
                      Paul McNeil Jr.'s 3-point shooting tracker, NCAA D1 & ACC
                      leaderboards, NC State & ACC record books, Preston Edmead's A/TO,
                      and Charlotte's scoring, team 3P%, and win-streak trackers.

Usage:
  python3 update_data.py            # Daily mode (ratings + trackers + core schedules + 3-day scoreboard;
                                    # runs full opponent schedule sweep automatically on first run or Mondays)
  python3 update_data.py --full     # Force full-season sweep of all ~55 NCSU/CLT opponents now
  python3 update_data.py --ratings  # Update ratings.json only (fast, ~3 seconds)
  python3 update_data.py --trackers # Update trackers.json only (all 5 storylines)
"""
import argparse
import json
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser

RATINGS_FILE = "ratings.json"
SCHEDULES_FILE = "schedules.json"
TRACKERS_FILE = "trackers.json"
ESPN_COMMON_V3 = "https://site.web.api.espn.com/apis/common/v3/sports/basketball/mens-college-basketball"

CORE_TEAMS = {
    "NCSU": {"espnId": "152", "rivals": ["150", "153", "154"]},                 # Duke, UNC, Wake Forest
    "CLT":  {"espnId": "2429", "rivals": ["2166", "151", "2026", "235"]},       # Davidson, ECU, App State, Memphis
}

ESPN_BASES = [
    "https://site.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball",
    "https://site.web.api.espn.com/apis/site/v2/sports/basketball/mens-college-basketball",
]

HEADERS = {
    "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/128.0.0.0 Safari/537.36",
    "Accept": "text/html,application/json,application/xhtml+xml,*/*;q=0.8",
    "Accept-Language": "en-US,en;q=0.9",
}

# Explicit cross-source aliases (Warren Nolan / BartTorvik / ESPN) -> canonical ESPN-friendly name
EXACT_ALIASES = {
    "north carolina state": "NC State",
    "n c state": "NC State",
    "nc state": "NC State",
    "connecticut": "UConn",
    "uconn": "UConn",
    "miami fl": "Miami",
    "miami": "Miami",
    "miami oh": "Miami (OH)",
    "pitt": "Pittsburgh",
    "pittsburgh": "Pittsburgh",
    "saint johns": "St. John's",
    "st johns": "St. John's",
    "saint marys college": "Saint Mary's",
    "saint marys": "Saint Mary's",
    "st marys": "Saint Mary's",
    "mississippi": "Ole Miss",
    "ole miss": "Ole Miss",
    "east tennessee state": "ETSU",
    "etsu": "ETSU",
    "north carolina at": "NC A&T",
    "nc at": "NC A&T",
    "north carolina a t": "NC A&T",
    "college of charleston": "Charleston",
    "florida gulf coast": "FGCU",
    "fgcu": "FGCU",
    "illinois chicago": "UIC",
    "uic": "UIC",
    "unc": "North Carolina",
    "north carolina": "North Carolina",
    "unc greensboro": "UNC Greensboro",
    "north carolina greensboro": "UNC Greensboro",
    "appalachian state": "Appalachian State",
    "app state": "Appalachian State",
    "texas am": "Texas A&M",
    "texas a m": "Texas A&M",
    "alabama am": "Alabama A&M",
    "alabama a m": "Alabama A&M",
    "florida atlantic": "Florida Atlantic",
    "fau": "Florida Atlantic",
    "south florida": "South Florida",
    "usf": "South Florida",
    "southern methodist": "SMU",
    "smu": "SMU",
    "texas christian": "TCU",
    "tcu": "TCU",
    "brigham young": "BYU",
    "byu": "BYU",
    "louisiana state": "LSU",
    "lsu": "LSU",
    "southern california": "USC",
    "usc": "USC",
    "virginia commonwealth": "VCU",
    "vcu": "VCU",
    "central florida": "UCF",
    "ucf": "UCF",
    "nevada las vegas": "UNLV",
    "unlv": "UNLV",
    "texas el paso": "UTEP",
    "utep": "UTEP",
    "texas san antonio": "UTSA",
    "utsa": "UTSA",
    "alabama birmingham": "UAB",
    "uab": "UAB",
    "massachusetts": "UMass",
    "umass": "UMass",
    "pennsylvania": "Penn",
    "penn": "Penn",
    "loyola chicago": "Loyola Chicago",
    "loyola il": "Loyola Chicago",
    "california": "California",
    "cal": "California",
    "cal baptist": "California Baptist",
    "california baptist": "California Baptist",
    "csu bakersfield": "Cal State Bakersfield",
    "cal state bakersfield": "Cal State Bakersfield",
    "csu fullerton": "Cal State Fullerton",
    "cal state fullerton": "Cal State Fullerton",
    "csu northridge": "Cal State Northridge",
    "cal state northridge": "Cal State Northridge",
    "csun": "Cal State Northridge",
    "uc santa barbara": "UC Santa Barbara",
    "ucsb": "UC Santa Barbara",
    "albany": "UAlbany",
    "ualbany": "UAlbany",
    "queens": "Queens",
    "queens nc": "Queens",
    "st thomas": "St. Thomas",
    "saint thomas": "St. Thomas",
    "saint thomas mn": "St. Thomas",
    "louisiana monroe": "UL Monroe",
    "ul monroe": "UL Monroe",
    "ulm": "UL Monroe",
    "louisiana lafayette": "Louisiana",
    "louisiana": "Louisiana",
    "sam houston state": "Sam Houston",
    "sam houston": "Sam Houston",
    "nicholls state": "Nicholls",
    "nicholls": "Nicholls",
    "mcneese state": "McNeese",
    "mcneese": "McNeese",
    "southeastern louisiana": "SE Louisiana",
    "se louisiana": "SE Louisiana",
    "texas am corpus christi": "Texas A&M-CC",
    "texas a m corpus christi": "Texas A&M-CC",
    "texas am commerce": "East Texas A&M",
    "east texas am": "East Texas A&M",
    "east texas a m": "East Texas A&M",
    "grambling state": "Grambling",
    "grambling": "Grambling",
    "omaha": "Omaha",
    "nebraska omaha": "Omaha",
    "kansas city": "Kansas City",
    "umkc": "Kansas City",
    "ut rio grande valley": "UT Rio Grande Valley",
    "utrgv": "UT Rio Grande Valley",
    "ut arlington": "UT Arlington",
    "texas arlington": "UT Arlington",
    "uta": "UT Arlington",
    "ut martin": "UT Martin",
    "tennessee martin": "UT Martin",
    "siu edwardsville": "SIU Edwardsville",
    "siue": "SIU Edwardsville",
    "southern mississippi": "Southern Miss",
    "southern miss": "Southern Miss",
    "central connecticut state": "Central Connecticut",
    "central connecticut": "Central Connecticut",
    "ccsu": "Central Connecticut",
    "fairleigh dickinson": "Fairleigh Dickinson",
    "fdu": "Fairleigh Dickinson",
    "long island": "LIU",
    "liu": "LIU",
    "liu brooklyn": "LIU",
    "saint francis pa": "Saint Francis",
    "st francis pa": "Saint Francis",
    "saint francis": "Saint Francis",
    "detroit mercy": "Detroit Mercy",
    "detroit": "Detroit Mercy",
    "purdue fort wayne": "Purdue Fort Wayne",
    "fort wayne": "Purdue Fort Wayne",
    "green bay": "Green Bay",
    "wisconsin green bay": "Green Bay",
    "milwaukee": "Milwaukee",
    "wisconsin milwaukee": "Milwaukee",
    "charleston": "Charleston",
    "charleston southern": "Charleston Southern",
    "nc central": "NC Central",
    "north carolina central": "NC Central",
    "sc state": "South Carolina State",
    "south carolina state": "South Carolina State",
    "prairie view am": "Prairie View A&M",
    "prairie view a m": "Prairie View A&M",
    "mississippi valley state": "Mississippi Valley State",
    "arkansas pine bluff": "Arkansas-Pine Bluff",
    "bethune cookman": "Bethune-Cookman",
    "gardner webb": "Gardner-Webb",
    "maryland eastern shore": "Maryland Eastern Shore",
    "umes": "Maryland Eastern Shore",
    "iu indy": "IU Indianapolis",
    "iu indianapolis": "IU Indianapolis",
    "iupui": "IU Indianapolis",
    "loyola md": "Loyola Maryland",
    "loyola maryland": "Loyola Maryland",
    "new orleans": "New Orleans",
    "lsu new orleans": "New Orleans",
    "uno": "New Orleans",
    "presbyterian": "Presbyterian",
    "presbyterian college": "Presbyterian",
    "seattle": "Seattle U",
    "seattle u": "Seattle U",
    "seattle university": "Seattle U",
    "southeast missouri": "Southeast Missouri State",
    "southeast missouri state": "Southeast Missouri State",
    "semo": "Southeast Missouri State",
    "texas am corpus chris": "Texas A&M-CC",
    "texas a m corpus chris": "Texas A&M-CC",
    "uncg": "UNC Greensboro",
    "uncw": "UNC Wilmington",
    "unc wilmington": "UNC Wilmington",
    "unca": "UNC Asheville",
    "unc asheville": "UNC Asheville",
    "usc upstate": "USC Upstate",
    "south carolina upstate": "USC Upstate",
    "le moyne": "Le Moyne",
    "lemoyne": "Le Moyne",
    "queens university": "Queens",
    "tarleton": "Tarleton State",
    "tarleton state": "Tarleton State",
    "miami ohio": "Miami (OH)",
    "fiu": "FIU",
    "florida international": "FIU",
    "little rock": "Little Rock",
    "arkansas little rock": "Little Rock",
    "southern": "Southern",
    "southern university": "Southern",
}


def normalize_key(name: str) -> str:
    """Normalize a team name into a clean lowercase matching key."""
    if not name:
        return ""
    s = name.lower().strip()
    s = s.replace("&", " ")
    s = re.sub(r"['’`.]", "", s)
    s = re.sub(r"[^a-z0-9\s]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    # Expand "st": "cal st ..." or trailing "... st" -> "state"; leading/middle "st ..." -> "saint"
    s = re.sub(r"\bcal st\b", "cal state", s)
    s = re.sub(r"\bst$", "state", s)
    s = re.sub(r"\bst\b", "saint", s)
    return s


def canonical_name(raw: str) -> str:
    k = normalize_key(raw)
    if k in EXACT_ALIASES:
        return EXACT_ALIASES[k]
    # Also strip trailing "(fl)" etc. if present in original
    no_paren = normalize_key(re.sub(r"\([^)]*\)", "", raw))
    if no_paren in EXACT_ALIASES:
        return EXACT_ALIASES[no_paren]
    return raw.strip()


def current_season_year() -> int:
    now = datetime.now(timezone.utc)
    return now.year + 1 if now.month >= 10 else now.year


def http_get_text(url: str, timeout: int = 25) -> str:
    req = urllib.request.Request(url, headers=HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read().decode("utf-8", errors="replace")


def http_get_espn_json(path_and_query: str, timeout: int = 20):
    last_err = None
    for base in ESPN_BASES:
        url = f"{base}{path_and_query}"
        try:
            text = http_get_text(url, timeout=timeout)
            return json.loads(text)
        except Exception as err:
            last_err = err
            time.sleep(0.4)
    raise RuntimeError(f"ESPN request failed for {path_and_query}: {last_err}")


def parse_int(val):
    if val is None:
        return None
    s = str(val).strip()
    m = re.match(r"^\d+$", s)
    return int(s) if m else None


# ------------------------------------------------------------------------------
# HTML Table Parser for Warren Nolan Compare Rankings
# ------------------------------------------------------------------------------
class SimpleTableParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tables = []
        self._in_table = False
        self._in_row = False
        self._in_cell = False
        self._cur_table = []
        self._cur_row = []
        self._cur_cell = []

    def handle_starttag(self, tag, attrs):
        t = tag.lower()
        if t == "table":
            self._in_table = True
            self._cur_table = []
        elif t == "tr" and self._in_table:
            self._in_row = True
            self._cur_row = []
        elif t in ("td", "th") and self._in_row:
            self._in_cell = True
            self._cur_cell = []

    def handle_endtag(self, tag):
        t = tag.lower()
        if t in ("td", "th") and self._in_cell:
            self._in_cell = False
            text = re.sub(r"\s+", " ", "".join(self._cur_cell)).strip()
            self._cur_row.append(text)
        elif t == "tr" and self._in_row:
            self._in_row = False
            if self._cur_row:
                self._cur_table.append(self._cur_row)
        elif t == "table" and self._in_table:
            self._in_table = False
            if self._cur_table:
                self.tables.append(self._cur_table)

    def handle_data(self, data):
        if self._in_cell:
            self._cur_cell.append(data)


def fetch_warren_nolan(season: int):
    """Scrape Warren Nolan's Compare Rankings table for NET, POM (KP), T-Rank (TVK), BPI, SOR, WAB."""
    url = f"https://www.warrennolan.com/basketball/{season}/compare-rankings"
    print(f"[ratings] Fetching Warren Nolan: {url}")
    html = http_get_text(url, timeout=25)
    parser = SimpleTableParser()
    parser.feed(html)

    target_table = None
    header_idx = -1
    col_map = {}

    for tbl in parser.tables:
        for i, row in enumerate(tbl[:5]):
            upper = [c.upper() for c in row]
            if "TEAM" in upper and ("NET" in upper or "POM" in upper):
                target_table = tbl
                header_idx = i
                for idx, col in enumerate(upper):
                    col_map[col] = idx
                break
        if target_table:
            break

    if not target_table:
        raise RuntimeError("Could not locate Compare Rankings table on Warren Nolan HTML")

    idx_team = col_map.get("TEAM", 0)
    idx_net = col_map.get("NET")
    idx_pom = col_map.get("POM")
    idx_trank = col_map.get("T-RANK")
    idx_bpi = col_map.get("BPI")
    idx_sor = col_map.get("SOR")
    idx_wab = col_map.get("WAB")

    results = {}
    for row in target_table[header_idx + 1 :]:
        if len(row) <= idx_team:
            continue
        raw_team = row[idx_team].strip()
        if not raw_team or raw_team.upper() == "TEAM":
            continue
        name = canonical_name(raw_team)

        def get_col(idx):
            return parse_int(row[idx]) if (idx is not None and idx < len(row)) else None

        results[name] = {
            "net": get_col(idx_net),
            "kp": get_col(idx_pom),
            "tvk": get_col(idx_trank),
            "bpi": get_col(idx_bpi),
            "sor": get_col(idx_sor),
            "wab": get_col(idx_wab),
            "sos": None,
            "raw_wn": raw_team,
        }

    print(f"[ratings] Parsed {len(results)} teams from Warren Nolan (NET + POM/KP + T-Rank)")
    return url, results


def fetch_barttorvik(season: int):
    """Fetch BartTorvik JSON for backup T-Rank and SOS."""
    url = f"https://barttorvik.com/{season}_team_results.json"
    print(f"[ratings] Fetching BartTorvik: {url}")
    rows = json.loads(http_get_text(url, timeout=25))
    out = {}
    for idx, row in enumerate(rows, start=1):
        if not isinstance(row, list) or len(row) < 3:
            continue
        rank = parse_int(row[0]) or idx
        raw_name = str(row[1]).strip()
        name = canonical_name(raw_name)
        # BartTorvik row[15] is often SOS or elite SOS depending on schema; compute rank safely if numeric
        sos_val = None
        if len(row) > 15 and isinstance(row[15], (int, float)):
            sos_val = float(row[15])
        out[name] = {"tvk": rank, "sos_raw": sos_val, "raw_tvk": raw_name}

    # Rank teams by sos_raw descending if available
    with_sos = [(k, v["sos_raw"]) for k, v in out.items() if v["sos_raw"] is not None]
    with_sos.sort(key=lambda x: x[1], reverse=True)
    for sos_rank, (k, _) in enumerate(with_sos, start=1):
        out[k]["sos"] = sos_rank

    print(f"[ratings] Parsed {len(out)} teams from BartTorvik")
    return url, out


def update_ratings(season: int):
    existing_payload = {}
    try:
        with open(RATINGS_FILE, "r", encoding="utf-8") as f:
            existing_payload = json.load(f)
    except Exception:
        pass

    wn_data = {}
    tvk_data = {}
    sources = []

    try:
        wn_url, wn_data = fetch_warren_nolan(season)
        sources.append(wn_url)
    except Exception as e:
        print(f"[ratings] WARNING: Warren Nolan fetch failed: {e}", file=sys.stderr)

    try:
        tvk_url, tvk_data = fetch_barttorvik(season)
        sources.append(tvk_url)
    except Exception as e:
        print(f"[ratings] WARNING: BartTorvik fetch failed: {e}", file=sys.stderr)

    if not wn_data and not tvk_data:
        print("[ratings] Both sources failed; keeping existing ratings.json untouched (updating checked_at).")
        if existing_payload:
            existing_payload["checked_at"] = datetime.now(timezone.utc).isoformat()
            with open(RATINGS_FILE, "w", encoding="utf-8") as f:
                json.dump(existing_payload, f, indent=2, sort_keys=True)
        return

    # Index fresh datasets and previous ratings.json by normalized key so partial
    # source failures (e.g., BartTorvik blocking a GitHub runner) never wipe out
    # previously captured SOS or ranking fields.
    wn_by_key = {normalize_key(name): (name, data) for name, data in wn_data.items()}
    tvk_by_key = {normalize_key(name): (name, data) for name, data in tvk_data.items()}
    existing_teams = existing_payload.get("teams") or {}
    prev_by_key = {normalize_key(name): (name, data) for name, data in existing_teams.items()}

    merged = {}
    norm_index = {}
    all_keys = sorted(set(wn_by_key.keys()) | set(tvk_by_key.keys()) | set(prev_by_key.keys()))
    preserved_sos_count = 0

    for key in all_keys:
        if not key:
            continue
        wn_entry = wn_by_key.get(key)
        tvk_entry = tvk_by_key.get(key)
        prev_entry = prev_by_key.get(key)
        w = wn_entry[1] if wn_entry else {}
        t = tvk_entry[1] if tvk_entry else {}
        p = prev_entry[1] if prev_entry else {}

        # Prefer Warren Nolan's display name, then BartTorvik, then previous saved name
        if wn_entry:
            display_name = wn_entry[0]
        elif tvk_entry:
            display_name = tvk_entry[0]
        else:
            display_name = prev_entry[0]
        if display_name.endswith(" St."):
            display_name = display_name[:-4] + " State"

        fresh_sos = t.get("sos")
        final_sos = fresh_sos if fresh_sos is not None else p.get("sos")
        if fresh_sos is None and final_sos is not None:
            preserved_sos_count += 1

        merged[display_name] = {
            "net": w.get("net") if w.get("net") is not None else p.get("net"),
            "kp": w.get("kp") if w.get("kp") is not None else p.get("kp"),
            "tvk": w.get("tvk") if w.get("tvk") is not None else (t.get("tvk") if t.get("tvk") is not None else p.get("tvk")),
            "sos": final_sos,
            "bpi": w.get("bpi") if w.get("bpi") is not None else p.get("bpi"),
        }

        norm_index[key] = display_name
        norm_index[normalize_key(display_name)] = display_name
        if w.get("raw_wn"):
            norm_index[normalize_key(w["raw_wn"])] = display_name
        if t.get("raw_tvk"):
            norm_index[normalize_key(t["raw_tvk"])] = display_name

    if preserved_sos_count > 0:
        print(f"[ratings] Preserved prior SOS for {preserved_sos_count} teams (BartTorvik unavailable or missing team).")

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "updated_at": now_iso,
        "checked_at": now_iso,
        "sos_updated_at": now_iso if tvk_data else existing_payload.get("sos_updated_at", existing_payload.get("updated_at")),
        "season": season,
        "sources": sources,
        "team_count": len(merged),
        "teams": merged,
        "normalized_index": norm_index,
    }
    with open(RATINGS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, sort_keys=True)
    print(f"[ratings] Saved {len(merged)} teams to {RATINGS_FILE}")


# ------------------------------------------------------------------------------
# ESPN Schedule & Scoreboard Normalization -> schedules.json
# ------------------------------------------------------------------------------
def parse_score(score_obj):
    if score_obj is None:
        return None
    if isinstance(score_obj, dict):
        v = score_obj.get("value", score_obj.get("displayValue"))
        if v is None or v == "":
            return None
        try:
            return int(float(v))
        except Exception:
            return None
    try:
        return int(float(score_obj))
    except Exception:
        return None


def compact_event(ev):
    comps = ev.get("competitions") or []
    if not comps:
        return None
    comp = comps[0]
    competitors = comp.get("competitors") or []
    if len(competitors) < 2:
        return None

    home = next((c for c in competitors if c.get("homeAway") == "home"), competitors[0])
    away = next((c for c in competitors if c.get("homeAway") == "away"), competitors[1])

    st_type = (comp.get("status") or ev.get("status") or {}).get("type", {})
    st_state = st_type.get("state", "pre")
    game_state = "live" if st_state == "in" else ("final" if st_state == "post" else "upcoming")

    def team_info(c):
        t = c.get("team") or {}
        tid = str(t.get("id", ""))
        name = t.get("shortDisplayName") or t.get("displayName") or "TBD"
        abbr = "NCSU" if tid == "152" else ("CLT" if tid == "2429" else (t.get("abbreviation") or name[:4].upper()))
        rank = (c.get("curatedRank") or {}).get("current")
        rank = int(rank) if (isinstance(rank, int) and 1 <= rank <= 25) else None
        score = None if game_state == "upcoming" else parse_score(c.get("score"))
        return {"id": tid, "name": name, "code": abbr, "rank": rank, "score": score}

    venue = comp.get("venue") or {}
    addr = venue.get("address") or {}
    venue_str = ", ".join([p for p in [venue.get("fullName"), addr.get("city"), addr.get("state")] if p]) or "TBD"

    broadcasts = comp.get("broadcasts") or comp.get("geoBroadcasts") or []
    tv = ""
    if broadcasts:
        b0 = broadcasts[0]
        if b0.get("names"):
            tv = b0["names"][0]
        elif isinstance(b0.get("media"), dict):
            tv = b0["media"].get("shortName", "")

    notes = comp.get("notes") or []
    espn_note = notes[0].get("headline", "") if notes else ""

    return {
        "id": str(ev.get("id")),
        "dateISO": ev.get("date"),
        "state": game_state,
        "statusDetail": st_type.get("shortDetail", ""),
        "neutral": bool(comp.get("neutralSite")),
        "venue": venue_str,
        "tv": tv,
        "note": espn_note,
        "away": team_info(away),
        "home": team_info(home),
    }


def fetch_espn_team_schedule(espn_id: str):
    data = http_get_espn_json(f"/teams/{espn_id}/schedule")
    out = []
    for ev in data.get("events") or []:
        c = compact_event(ev)
        if c:
            out.append(c)
    return out


def update_schedules(force_full: bool = False):
    existing = {}
    try:
        with open(SCHEDULES_FILE, "r", encoding="utf-8") as f:
            existing = json.load(f)
    except Exception:
        pass

    events_by_id = {e["id"]: e for e in existing.get("events", []) if "id" in e}

    # Decide whether to do a full opponent sweep:
    # - Always on first run (no existing schedules.json)
    # - Always when --full is passed
    # - Automatically on Mondays (weekday == 0) to catch flex-scheduled TV/tip changes
    is_monday = datetime.now(timezone.utc).weekday() == 0
    do_full = force_full or (len(events_by_id) == 0) or is_monday

    # 1. Always refresh core tracked teams + rivals (10 teams -> ~11 seconds total)
    core_ids = []
    for cfg in CORE_TEAMS.values():
        core_ids.append(cfg["espnId"])
        core_ids.extend(cfg["rivals"])
    core_ids = list(dict.fromkeys(core_ids))

    ncsu_opp_ids = set()
    clt_opp_ids = set()

    print(f"[schedules] Fetching core teams & rivals ({len(core_ids)} teams)...")
    for idx, tid in enumerate(core_ids):
        try:
            games = fetch_espn_team_schedule(tid)
            for g in games:
                events_by_id[g["id"]] = g
                if tid == "152":
                    opp = g["away"]["id"] if g["home"]["id"] == "152" else g["home"]["id"]
                    if opp:
                        ncsu_opp_ids.add(opp)
                elif tid == "2429":
                    opp = g["away"]["id"] if g["home"]["id"] == "2429" else g["home"]["id"]
                    if opp:
                        clt_opp_ids.add(opp)
            print(f"  - team {tid}: {len(games)} games")
        except Exception as e:
            print(f"  - WARNING team {tid} failed: {e}", file=sys.stderr)
        if idx < len(core_ids) - 1:
            time.sleep(1.0)

    # 2. Full opponent sweep (polite 1.1s pacing so ESPN never throttles)
    if do_full:
        opp_ids = sorted((ncsu_opp_ids | clt_opp_ids) - set(core_ids))
        print(f"[schedules] Full sweep mode: fetching {len(opp_ids)} opponent schedules (~{int(len(opp_ids)*1.1)}s)...")
        for idx, tid in enumerate(opp_ids):
            try:
                games = fetch_espn_team_schedule(tid)
                for g in games:
                    events_by_id[g["id"]] = g
            except Exception as e:
                print(f"  - WARNING opponent {tid} failed: {e}", file=sys.stderr)
            if idx < len(opp_ids) - 1:
                time.sleep(1.1)
    else:
        # Daily lightweight update: refresh Yesterday, Today, Tomorrow from single D1 scoreboard endpoint
        print("[schedules] Daily mode: refreshing 3-day ESPN D1 scoreboard...")
        now = datetime.now(timezone.utc)
        for offset in (-1, 0, 1):
            dt = (now + timedelta(days=offset)).strftime("%Y%m%d")
            try:
                sb = http_get_espn_json(f"/scoreboard?groups=50&limit=300&dates={dt}")
                for ev in sb.get("events") or []:
                    c = compact_event(ev)
                    if c and c["id"] in events_by_id:
                        events_by_id[c["id"]] = c
            except Exception as e:
                print(f"  - WARNING scoreboard {dt} failed: {e}", file=sys.stderr)
            time.sleep(0.8)

    if not events_by_id:
        print("[schedules] No events fetched; refusing to overwrite existing schedules.json.")
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "updated_at": now_iso,
        "full_sweep_at": now_iso if do_full else existing.get("full_sweep_at", now_iso),
        "event_count": len(events_by_id),
        "events": list(events_by_id.values()),
    }
    with open(SCHEDULES_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, separators=(",", ":"))
    print(f"[schedules] Saved {len(events_by_id)} deduplicated games to {SCHEDULES_FILE}")


# ------------------------------------------------------------------------------
# Paul McNeil Jr. (NC State) 3-Point Shooting & Record-Book Tracker (stored in trackers.json)
# ------------------------------------------------------------------------------
MCNEIL_PRIOR_SEASONS = [
    {"season": "2024-25", "class": "Fr.", "gp": 24, "fg3m": 16, "fg3a": 45, "fg3_pct": 35.6},
    {"season": "2025-26", "class": "So.", "gp": 34, "fg3m": 105, "fg3a": 246, "fg3_pct": 42.7},
]

# Verified NC State Men's Basketball All-Time 3-Point Record Books (Sports-Reference / GoPack)
NCSU_SEASON_3PM_RECORDS = [
    {"player": "Paul McNeil Jr.", "season": "2025-26", "val": 105},
    {"player": "DJ Horne", "season": "2023-24", "val": 105},
    {"player": "Scott Wood", "season": "2012-13", "val": 104},
    {"player": "Rodney Monroe", "season": "1990-91", "val": 104},
    {"player": "Terquavion Smith", "season": "2021-22", "val": 96},
    {"player": "Scott Wood", "season": "2011-12", "val": 95},
    {"player": "Ralston Turner", "season": "2014-15", "val": 94},
    {"player": "Tom Gugliotta", "season": "1991-92", "val": 93},
    {"player": "Terquavion Smith", "season": "2022-23", "val": 91},
    {"player": "Rodney Monroe", "season": "1988-89", "val": 85},
]

NCSU_SEASON_3PA_RECORDS = [
    {"player": "Terquavion Smith", "season": "2022-23", "val": 271},
    {"player": "Terquavion Smith", "season": "2021-22", "val": 260},
    {"player": "DJ Horne", "season": "2023-24", "val": 260},
    {"player": "Ralston Turner", "season": "2014-15", "val": 256},
    {"player": "Paul McNeil Jr.", "season": "2025-26", "val": 246},
    {"player": "Maverick Rowan", "season": "2015-16", "val": 241},
    {"player": "Rodney Monroe", "season": "1990-91", "val": 239},
    {"player": "Scott Wood", "season": "2012-13", "val": 236},
    {"player": "Tom Gugliotta", "season": "1991-92", "val": 233},
    {"player": "Scott Wood", "season": "2011-12", "val": 232},
]

NCSU_SEASON_3PCT_RECORDS = [
    {"player": "Rodney Monroe", "season": "1989-90", "val": 48.3},
    {"player": "Scott Wood", "season": "2012-13", "val": 44.1},
    {"player": "Clint Harrison", "season": "1997-98", "val": 43.7},
    {"player": "Rodney Monroe", "season": "1990-91", "val": 43.5},
    {"player": "Paul McNeil Jr.", "season": "2025-26", "val": 42.7},
    {"player": "Scott Wood", "season": "2011-12", "val": 40.9},
    {"player": "DJ Horne", "season": "2023-24", "val": 40.4},
    {"player": "Rodney Monroe", "season": "1988-89", "val": 40.1},
    {"player": "Tom Gugliotta", "season": "1991-92", "val": 39.9},
]

NCSU_CAREER_3PM_RECORDS = [
    {"player": "Scott Wood", "seasons": "2009-13", "val": 334},
    {"player": "Rodney Monroe", "seasons": "1987-91", "val": 322},
    {"player": "Engin Atsur", "seasons": "2003-07", "val": 223},
    {"player": "Archie Miller", "seasons": "1997-02", "val": 218},
    {"player": "Braxton Beverly", "seasons": "2017-21", "val": 218},
    {"player": "Ilian Evtimov", "seasons": "2001-06", "val": 199},
    {"player": "Lakista McCuller", "seasons": "1991-95", "val": 197},
    {"player": "Terquavion Smith", "seasons": "2021-23", "val": 187},
    {"player": "Tom Gugliotta", "seasons": "1988-92", "val": 183},
    {"player": "Curtis Marshall", "seasons": "1991-96", "val": 179},
]

NCSU_CAREER_3PA_RECORDS = [
    {"player": "Scott Wood", "seasons": "2009-13", "val": 809},
    {"player": "Rodney Monroe", "seasons": "1987-91", "val": 739},
    {"player": "Braxton Beverly", "seasons": "2017-21", "val": 589},
    {"player": "Engin Atsur", "seasons": "2003-07", "val": 578},
    {"player": "Lakista McCuller", "seasons": "1991-95", "val": 564},
    {"player": "Terquavion Smith", "seasons": "2021-23", "val": 531},
    {"player": "Archie Miller", "seasons": "1997-02", "val": 509},
    {"player": "Ilian Evtimov", "seasons": "2001-06", "val": 508},
    {"player": "Anthony Grundy", "seasons": "1998-02", "val": 493},
    {"player": "Curtis Marshall", "seasons": "1991-96", "val": 487},
]

NCSU_CAREER_3PCT_RECORDS = [
    {"player": "Rodney Monroe", "seasons": "1987-91", "val": 43.6},
    {"player": "Scott Wood", "seasons": "2009-13", "val": 41.3},
]

# Verified ACC Single-Season 3-Point Record Books — Top 50 (Sports-Reference, since 1986-87)
ACC_SEASON_3PM_RECORDS = [
    {"player": "J.J. Redick", "school": "Duke", "season": "2005-06", "val": 139},
    {"player": "Dennis Scott", "school": "Georgia Tech", "season": "1989-90", "val": 137},
    {"player": "Jay Williams", "school": "Duke", "season": "2000-01", "val": 132},
    {"player": "Curtis Staples", "school": "Virginia", "season": "1997-98", "val": 130},
    {"player": "Shane Battier", "school": "Duke", "season": "2000-01", "val": 124},
    {"player": "J.J. Redick", "school": "Duke", "season": "2004-05", "val": 121},
    {"player": "Kyle Guy", "school": "Virginia", "season": "2018-19", "val": 120},
    {"player": "Dennis Scott", "school": "Georgia Tech", "season": "1988-89", "val": 116},
    {"player": "RJ Davis", "school": "North Carolina", "season": "2023-24", "val": 113},
    {"player": "Ryan Conwell", "school": "Louisville", "season": "2025-26", "val": 112},
    {"player": "Andrew White", "school": "Syracuse", "season": "2016-17", "val": 112},
    {"player": "Trajan Langdon", "school": "Duke", "season": "1998-99", "val": 112},
    {"player": "Blake Hinson", "school": "Pittsburgh", "season": "2023-24", "val": 110},
    {"player": "Jon Scheyer", "school": "Duke", "season": "2009-10", "val": 110},
    {"player": "Tim Pickett", "school": "Florida State", "season": "2003-04", "val": 110},
    {"player": "Adam Smith", "school": "Georgia Tech", "season": "2015-16", "val": 109},
    {"player": "Jay Williams", "school": "Duke", "season": "2001-02", "val": 108},
    {"player": "Reyne Smith", "school": "Louisville", "season": "2024-25", "val": 107},
    {"player": "Paul McNeil Jr.", "school": "NC State", "season": "2025-26", "val": 105},
    {"player": "Joseph Girard", "school": "Clemson", "season": "2023-24", "val": 105},
    {"player": "DJ Horne", "school": "NC State", "season": "2023-24", "val": 105},
    {"player": "Justin Jackson", "school": "North Carolina", "season": "2016-17", "val": 105},
    {"player": "Scott Wood", "school": "NC State", "season": "2012-13", "val": 104},
    {"player": "Rodney Monroe", "school": "NC State", "season": "1990-91", "val": 104},
    {"player": "Curtis Staples", "school": "Virginia", "season": "1994-95", "val": 103},
    {"player": "Grayson Allen", "school": "Duke", "season": "2017-18", "val": 102},
    {"player": "Quinn Cook", "school": "Duke", "season": "2014-15", "val": 102},
    {"player": "J.J. Redick", "school": "Duke", "season": "2003-04", "val": 102},
    {"player": "Isaiah Evans", "school": "Duke", "season": "2025-26", "val": 101},
    {"player": "Isaac McKneely", "school": "Virginia", "season": "2024-25", "val": 101},
    {"player": "Jack McClinton", "school": "Miami", "season": "2008-09", "val": 101},
    {"player": "Craig Dawson", "school": "Wake Forest", "season": "2001-02", "val": 100},
    {"player": "Terrell McIntyre", "school": "Clemson", "season": "1998-99", "val": 99},
    {"player": "Jon Barry", "school": "Georgia Tech", "season": "1991-92", "val": 99},
    {"player": "Brady Manek", "school": "North Carolina", "season": "2021-22", "val": 98},
    {"player": "Jared Wilson-Frame", "school": "Pittsburgh", "season": "2018-19", "val": 98},
    {"player": "Matt Farrell", "school": "Notre Dame", "season": "2017-18", "val": 98},
    {"player": "Tony Akins", "school": "Georgia Tech", "season": "2001-02", "val": 98},
    {"player": "Curtis Staples", "school": "Virginia", "season": "1996-97", "val": 98},
    {"player": "Dennis Scott", "school": "Georgia Tech", "season": "1987-88", "val": 98},
    {"player": "Blake Hinson", "school": "Pittsburgh", "season": "2022-23", "val": 97},
    {"player": "Buddy Boeheim", "school": "Syracuse", "season": "2019-20", "val": 97},
    {"player": "Gary Trent Jr.", "school": "Duke", "season": "2017-18", "val": 97},
    {"player": "Justin Gray", "school": "Wake Forest", "season": "2003-04", "val": 97},
    {"player": "Isaac McKneely", "school": "Louisville", "season": "2025-26", "val": 96},
    {"player": "Terquavion Smith", "school": "NC State", "season": "2021-22", "val": 96},
    {"player": "Cameron Johnson", "school": "North Carolina", "season": "2018-19", "val": 96},
    {"player": "Randolph Childress", "school": "Wake Forest", "season": "1992-93", "val": 96},
    {"player": "Seth Curry", "school": "Duke", "season": "2012-13", "val": 95},
    {"player": "Scott Wood", "school": "NC State", "season": "2011-12", "val": 95},
    {"player": "Justin Gray", "school": "Wake Forest", "season": "2005-06", "val": 95},
    {"player": "J.J. Redick", "school": "Duke", "season": "2002-03", "val": 95},
    {"player": "Will Solomon", "school": "Clemson", "season": "2000-01", "val": 95},
    {"player": "Shammond Williams", "school": "North Carolina", "season": "1996-97", "val": 95},
]

# Verified ACC Single-Season 3P% Leaders Since 1992-93 (min 2.5 3PM/G & 75% team games)
ACC_SEASON_3PCT_RECORDS = [
    {"player": "Cameron Johnson", "school": "North Carolina", "season": "2018-19", "val": 45.7},
    {"player": "Travis Best", "school": "Georgia Tech", "season": "1992-93", "val": 45.7},
    {"player": "Jack McClinton", "school": "Miami", "season": "2008-09", "val": 45.3},
]

MCNEIL_LEADERBOARD_SPECS = [
    {
        "key": "three_pm_pg",
        "label": "3PM Per Game",
        "short_label": "3PM/G",
        "sort": "offensive.avgThreePointFieldGoalsMade:desc",
        "stat_name": "avgThreePointFieldGoalsMade",
        "fmt": "dec1",
    },
    {
        "key": "three_pm_total",
        "label": "Total 3-Pointers Made",
        "short_label": "3PM",
        "sort": "offensive.threePointFieldGoalsMade:desc",
        "stat_name": "threePointFieldGoalsMade",
        "fmt": "int",
    },
    {
        "key": "three_pa_pg",
        "label": "3PA Per Game",
        "short_label": "3PA/G",
        "sort": "offensive.avgThreePointFieldGoalsAttempted:desc",
        "stat_name": "avgThreePointFieldGoalsAttempted",
        "fmt": "dec1",
    },
    {
        "key": "three_pa_total",
        "label": "Total 3-Pointers Attempted",
        "short_label": "3PA",
        "sort": "offensive.threePointFieldGoalsAttempted:desc",
        "stat_name": "threePointFieldGoalsAttempted",
        "fmt": "int",
    },
    {
        "key": "three_pct",
        "label": "3-Point Percentage",
        "short_label": "3P%",
        "sort": "offensive.threePointFieldGoalPct:desc",
        "stat_name": "threePointFieldGoalPct",
        "fmt": "pct1",
    },
]


def parse_float(val):
    if val is None:
        return None
    s = str(val).strip().replace(",", "").replace("%", "")
    if not s or s in ("--", "-", "N/A"):
        return None
    try:
        return float(s)
    except Exception:
        return None


def parse_made_att(val):
    """Parse '7-14' -> (7, 14)."""
    if not val:
        return None, None
    m = re.match(r"^\s*(\d+)\s*[-/]\s*(\d+)\s*$", str(val))
    if not m:
        return None, None
    return int(m.group(1)), int(m.group(2))


def is_mcneil_name(name: str) -> bool:
    s = normalize_key(name or "")
    return "mcneil" in s and "paul" in s


def parse_espn_byathlete_response(data, stat_name: str, top_n: int = 15):
    """Parse ESPN statistics/byathlete JSON dynamically via category header names."""
    cat_maps = {}
    for cat in data.get("categories") or []:
        cname = cat.get("name")
        names = cat.get("names") or []
        if cname and names:
            cat_maps[cname] = {n: i for i, n in enumerate(names)}

    def extract_stats(row):
        flat = {}
        for c in row.get("categories") or []:
            cname = c.get("name")
            totals = c.get("totals") or []
            idx_map = cat_maps.get(cname) or {}
            for k, i in idx_map.items():
                if i < len(totals):
                    flat[k] = totals[i]
        return flat

    leaders = []
    mcneil_entry = None
    mcneil_rank = None

    athletes = data.get("athletes") or []
    for pos, row in enumerate(athletes, start=1):
        ath = row.get("athlete") or {}
        name = ath.get("displayName") or ath.get("shortName") or ""
        tid = str(ath.get("teamId") or "")
        team = ath.get("teamShortName") or ath.get("teamName") or ath.get("teamUId") or ""
        aid = str(ath.get("id") or "")
        stats = extract_stats(row)

        val = parse_float(stats.get(stat_name))
        gp = parse_int(stats.get("gamesPlayed"))
        fg3m = parse_int(stats.get("threePointFieldGoalsMade"))
        fg3a = parse_int(stats.get("threePointFieldGoalsAttempted"))
        fg3_pg = parse_float(stats.get("avgThreePointFieldGoalsMade"))
        fg3a_pg = parse_float(stats.get("avgThreePointFieldGoalsAttempted"))
        fg3_pct = parse_float(stats.get("threePointFieldGoalPct"))
        ppg = parse_float(stats.get("avgPoints"))
        pts = parse_int(stats.get("points"))
        mpg = parse_float(stats.get("avgMinutes"))
        fg_pct = parse_float(stats.get("fieldGoalPct"))
        ft_pct = parse_float(stats.get("freeThrowPct"))
        fga = parse_int(stats.get("fieldGoalsAttempted"))
        fgm = parse_int(stats.get("fieldGoalsMade"))
        ast = parse_int(stats.get("assists"))
        to = parse_int(stats.get("turnovers"))
        apg = parse_float(stats.get("avgAssists"))
        topg = parse_float(stats.get("avgTurnovers"))
        ato = parse_float(stats.get("assistTurnoverRatio"))
        if ato is None and ast is not None and to:
            ato = round(ast / float(to), 2)

        entry = {
            "rank": pos,
            "athlete_id": aid,
            "name": name,
            "team": team,
            "team_id": tid,
            "gp": gp,
            "val": val,
            "fg3m": fg3m,
            "fg3a": fg3a,
            "fg3_pg": fg3_pg,
            "fg3a_pg": fg3a_pg,
            "fg3_pct": fg3_pct,
            "ppg": ppg,
            "pts": pts,
            "mpg": mpg,
            "fg_pct": fg_pct,
            "ft_pct": ft_pct,
            "fgm": fgm,
            "fga": fga,
            "ast": ast,
            "to": to,
            "apg": apg,
            "topg": topg,
            "ato": ato,
        }
        if len(leaders) < top_n:
            leaders.append(entry)
        if is_mcneil_name(name):
            mcneil_rank = pos
            mcneil_entry = entry

    return {
        "mcneil_rank": mcneil_rank,
        "mcneil_val": mcneil_entry["val"] if mcneil_entry else None,
        "mcneil_row": mcneil_entry,
        "leaders": leaders,
        "sample_size": len(athletes),
    }


def fetch_espn_byathlete(sort_param: str, limit: int = 100, page: int = 1, conference: str = None):
    qs = f"region=us&lang=en&contentorigin=espn&isqualified=true&page={page}&limit={limit}&sort={sort_param}"
    if conference:
        qs += f"&conference={conference}"
    url = f"{ESPN_COMMON_V3}/statistics/byathlete?{qs}"
    return json.loads(http_get_text(url, timeout=20))


def build_ranked_boards_from_pool(pool: list, top_n: int = 15, pct_min_3pm_pg: float = 2.5):
    """Build clean, NCAA-qualified leaderboards from a deduplicated D1 player pool.

    Filters out 1-2 game non-D1 exhibition opponents (e.g., D2/D3 teams that played
    1 game against a D1 school and show up as 100% qualified in ESPN's raw feed).
    """
    max_gp = max((p.get("gp") or 0) for p in pool) if pool else 0
    min_gp = max(5, int(round(max_gp * 0.55))) if max_gp >= 8 else max(1, max_gp - 1)
    qualified = [p for p in pool if (p.get("gp") or 0) >= min_gp]

    boards = {}
    for spec in MCNEIL_LEADERBOARD_SPECS:
        k = spec["key"]
        if k == "three_pm_pg":
            metric_fn = lambda p: p.get("fg3_pg")
            elig = qualified
        elif k == "three_pm_total":
            metric_fn = lambda p: p.get("fg3m")
            elig = qualified
        elif k == "three_pa_pg":
            metric_fn = lambda p: p.get("fg3a_pg")
            elig = qualified
        elif k == "three_pa_total":
            metric_fn = lambda p: p.get("fg3a")
            elig = qualified
        else:  # three_pct — NCAA requires >= 2.5 3PM/G
            metric_fn = lambda p: p.get("fg3_pct")
            elig = [p for p in qualified if (p.get("fg3_pg") or 0) >= pct_min_3pm_pg]

        ranked = [p for p in elig if metric_fn(p) is not None]
        ranked.sort(key=lambda p: (metric_fn(p), p.get("fg3m") or 0), reverse=True)

        leaders = []
        mcneil_rank = None
        mcneil_row = None
        prev_val = None
        cur_rank = 0
        for idx, p in enumerate(ranked, start=1):
            v = metric_fn(p)
            if v != prev_val:
                cur_rank = idx
                prev_val = v
            row_copy = dict(p)
            row_copy["rank"] = cur_rank
            row_copy["val"] = v
            if len(leaders) < top_n:
                leaders.append(row_copy)
            if is_mcneil_name(p.get("name") or ""):
                mcneil_rank = cur_rank
                mcneil_row = row_copy

        boards[k] = {
            "mcneil_rank": mcneil_rank,
            "mcneil_val": mcneil_row["val"] if mcneil_row else None,
            "mcneil_row": mcneil_row,
            "leaders": leaders,
            "sample_size": len(ranked),
        }
    return boards


def find_mcneil_athlete_id():
    """Resolve Paul McNeil Jr.'s ESPN athlete ID from NC State's live roster."""
    try:
        roster = http_get_espn_json("/teams/152/roster")
        for a in roster.get("athletes") or []:
            if is_mcneil_name(a.get("displayName") or a.get("fullName") or ""):
                return str(a.get("id"))
    except Exception as e:
        print(f"[mcneil] WARNING: Roster lookup failed: {e}", file=sys.stderr)
    return None


def parse_espn_gamelog(data):
    """Extract normalized 2026-27 game log rows from ESPN athlete gamelog JSON."""
    names = data.get("names") or []
    idx = {n: i for i, n in enumerate(names)}
    events_meta = data.get("events") or {}
    games = []

    for st in data.get("seasonTypes") or []:
        for cat in st.get("categories") or []:
            for ev in cat.get("events") or []:
                eid = str(ev.get("eventId") or "")
                stats = ev.get("stats") or []
                meta = events_meta.get(eid) or {}

                def get_s(key):
                    i = idx.get(key)
                    return stats[i] if (i is not None and i < len(stats)) else None

                fg3m, fg3a = parse_made_att(get_s("threePointFieldGoalsMade-threePointFieldGoalsAttempted"))
                fgm, fga = parse_made_att(get_s("fieldGoalsMade-fieldGoalsAttempted"))
                ftm, fta = parse_made_att(get_s("freeThrowsMade-freeThrowsAttempted"))
                pts = parse_int(get_s("points"))
                mins = parse_int(get_s("minutes"))
                ast = parse_int(get_s("assists"))
                to = parse_int(get_s("turnovers"))
                reb = parse_int(get_s("totalRebounds"))
                fg3_pct = parse_float(get_s("threePointFieldGoalPct"))
                if fg3_pct is None and fg3m is not None and fg3a:
                    fg3_pct = round(100.0 * fg3m / fg3a, 1)

                opp_obj = meta.get("opponent") or {}
                opp_name = opp_obj.get("displayName") or opp_obj.get("abbreviation") or "Opponent"
                at_vs = meta.get("atVs") or "vs"
                res_str = meta.get("gameResult") or ""
                score_str = meta.get("score") or ""
                result_label = f"{res_str} {score_str}".strip()

                games.append({
                    "event_id": eid,
                    "date": (meta.get("gameDate") or "")[:10],
                    "opponent": f"{at_vs} {opp_name}".strip(),
                    "result": result_label,
                    "min": mins,
                    "pts": pts,
                    "fgm": fgm,
                    "fga": fga,
                    "ftm": ftm,
                    "fta": fta,
                    "fg3m": fg3m,
                    "fg3a": fg3a,
                    "fg3_pct": fg3_pct,
                    "ast": ast,
                    "to": to,
                    "reb": reb,
                })

    games.sort(key=lambda g: g.get("date") or "", reverse=True)
    return games


def insert_live_record(records, live_entry, top_n: int = 10, dedupe_same_season: bool = False):
    """Insert a live McNeil entry into an all-time record list and compute rank + milestones."""
    combined = [dict(r, is_live=False) for r in records]
    if dedupe_same_season:
        combined = [r for r in combined if not (r.get("player") == live_entry["player"] and r.get("season") == live_entry.get("season"))]
    entry = dict(live_entry, is_live=True)
    combined.append(entry)
    combined.sort(key=lambda x: (x["val"] if x["val"] is not None else -1, 1 if x["is_live"] else 0), reverse=True)

    # Compute competition ranks (1, 1, 3, ...)
    prev_val = None
    cur_rank = 0
    live_rank = None
    for i, item in enumerate(combined, start=1):
        if item["val"] != prev_val:
            cur_rank = i
            prev_val = item["val"]
        item["rank"] = cur_rank
        if item["is_live"]:
            live_rank = cur_rank

    record_val = combined[0]["val"] if combined else None
    next_target = None
    for item in combined:
        if not item["is_live"] and item["val"] is not None and live_entry["val"] is not None and item["val"] > live_entry["val"]:
            next_target = item  # keeps overwriting until the closest one just above live_entry

    return {
        "live_rank": live_rank,
        "live_val": live_entry["val"],
        "record_val": record_val,
        "needed_to_tie_record": max(0, int(record_val - live_entry["val"])) if (isinstance(record_val, int) and isinstance(live_entry["val"], int)) else None,
        "needed_to_break_record": max(0, int(record_val - live_entry["val"] + 1)) if (isinstance(record_val, int) and isinstance(live_entry["val"], int)) else None,
        "next_target": {
            "player": next_target["player"],
            "val": next_target["val"],
            "rank": next_target["rank"],
            "needed": (next_target["val"] - live_entry["val"] + 1) if isinstance(next_target["val"], int) else round(next_target["val"] - live_entry["val"], 1),
        } if next_target else None,
        "top": combined[:top_n],
    }


def build_mcneil_payload(season: int, athlete_id: str, ncaa_boards: dict, acc_boards: dict, game_log: list):
    """Assemble the complete Paul McNeil Jr. tracker structure for trackers.json from live leaderboards + game log."""
    season_label = f"{season - 1}-{str(season)[-2:]}"

    # Derive season stats from the best available live row or game log
    mc_row = None
    for spec in MCNEIL_LEADERBOARD_SPECS:
        k = spec["key"]
        if ncaa_boards.get(k, {}).get("mcneil_row"):
            mc_row = ncaa_boards[k]["mcneil_row"]
            break
        if acc_boards.get(k, {}).get("mcneil_row"):
            mc_row = acc_boards[k]["mcneil_row"]
            break

    # Fall back to aggregating game log if ESPN leaderboard row wasn't present
    gl_gp = len(game_log)
    gl_3pm = sum(g["fg3m"] for g in game_log if g.get("fg3m") is not None) if game_log else 0
    gl_3pa = sum(g["fg3a"] for g in game_log if g.get("fg3a") is not None) if game_log else 0
    gl_pts = sum(g["pts"] for g in game_log if g.get("pts") is not None) if game_log else 0
    gl_fga = sum(g["fga"] for g in game_log if g.get("fga") is not None) if game_log else 0

    gp = (mc_row.get("gp") if mc_row else None) or gl_gp
    fg3m = (mc_row.get("fg3m") if mc_row else None) if (mc_row and mc_row.get("fg3m") is not None) else gl_3pm
    fg3a = (mc_row.get("fg3a") if mc_row else None) if (mc_row and mc_row.get("fg3a") is not None) else gl_3pa
    fg3_pg = (mc_row.get("fg3_pg") if mc_row else None) or (round(fg3m / gp, 2) if gp else None)
    fg3a_pg = (mc_row.get("fg3a_pg") if mc_row else None) or (round(fg3a / gp, 2) if gp else None)
    fg3_pct = (mc_row.get("fg3_pct") if mc_row else None) or (round(100.0 * fg3m / fg3a, 1) if fg3a else None)
    ppg = (mc_row.get("ppg") if mc_row else None) or (round(gl_pts / gp, 1) if gp else None)
    pts = (mc_row.get("pts") if mc_row else None) or gl_pts
    fga = (mc_row.get("fga") if mc_row else None) or gl_fga

    three_pt_rate = round(100.0 * fg3a / fga, 1) if fga else None
    three_pt_pts_share = round(100.0 * (fg3m * 3) / pts, 1) if pts else None

    games_5plus = sum(1 for g in game_log if (g.get("fg3m") or 0) >= 5)
    games_3plus = sum(1 for g in game_log if (g.get("fg3m") or 0) >= 3)
    season_high_game = max(game_log, key=lambda g: g.get("fg3m") or -1) if game_log else None

    last5 = game_log[:5]
    l5_3m = sum(g["fg3m"] for g in last5 if g.get("fg3m") is not None)
    l5_3a = sum(g["fg3a"] for g in last5 if g.get("fg3a") is not None)
    last5_split = {
        "games": len(last5),
        "fg3m": l5_3m,
        "fg3a": l5_3a,
        "fg3_pg": round(l5_3m / len(last5), 1) if last5 else None,
        "fg3_pct": round(100.0 * l5_3m / l5_3a, 1) if l5_3a else None,
    }

    # Career totals
    prior_3m = sum(s["fg3m"] for s in MCNEIL_PRIOR_SEASONS)
    prior_3a = sum(s["fg3a"] for s in MCNEIL_PRIOR_SEASONS)
    prior_gp = sum(s["gp"] for s in MCNEIL_PRIOR_SEASONS)
    career_3m = prior_3m + (fg3m or 0)
    career_3a = prior_3a + (fg3a or 0)
    career_gp = prior_gp + (gp or 0)
    career_3pct = round(100.0 * career_3m / career_3a, 1) if career_3a else None

    # Pace projections (32-game regular season + ACC Tourney, 34-game with NCAA Tourney)
    pace_32 = round(fg3_pg * 32) if fg3_pg else None
    pace_34 = round(fg3_pg * 34) if fg3_pg else None
    pace_3pa_32 = round(fg3a_pg * 32) if fg3a_pg else None

    # Record book trackers
    records = {
        "ncsu_season_3pm": insert_live_record(
            NCSU_SEASON_3PM_RECORDS,
            {"player": "Paul McNeil Jr.", "season": season_label, "val": fg3m},
            top_n=10,
            dedupe_same_season=True,
        ),
        "ncsu_season_3pa": insert_live_record(
            NCSU_SEASON_3PA_RECORDS,
            {"player": "Paul McNeil Jr.", "season": season_label, "val": fg3a},
            top_n=10,
            dedupe_same_season=True,
        ),
        "ncsu_season_3pct": insert_live_record(
            NCSU_SEASON_3PCT_RECORDS,
            {"player": "Paul McNeil Jr.", "season": season_label, "val": fg3_pct},
            top_n=10,
            dedupe_same_season=True,
        ),
        "ncsu_career_3pm": insert_live_record(
            NCSU_CAREER_3PM_RECORDS,
            {"player": "Paul McNeil Jr.", "seasons": f"2024-{str(season)[-2:]}", "val": career_3m},
            top_n=10,
        ),
        "ncsu_career_3pa": insert_live_record(
            NCSU_CAREER_3PA_RECORDS,
            {"player": "Paul McNeil Jr.", "seasons": f"2024-{str(season)[-2:]}", "val": career_3a},
            top_n=10,
        ),
        "ncsu_career_3pct": insert_live_record(
            NCSU_CAREER_3PCT_RECORDS,
            {"player": "Paul McNeil Jr.", "seasons": f"2024-{str(season)[-2:]}", "val": career_3pct},
            top_n=5,
        ),
        "ncsu_single_game_3pm": {
            "record_val": 11,
            "record_holder": "Paul McNeil Jr. (vs. Texas Southern, Dec 17, 2025 — T-#1 ACC)",
            "season_high_val": season_high_game["fg3m"] if season_high_game else None,
            "season_high_detail": f"{season_high_game['fg3m']}-{season_high_game['fg3a']} {season_high_game['opponent']} ({season_high_game['date']})" if season_high_game else None,
        },
        "acc_season_3pm": insert_live_record(
            ACC_SEASON_3PM_RECORDS,
            {"player": "Paul McNeil Jr.", "school": "NC State", "season": season_label, "val": fg3m},
            top_n=10,
            dedupe_same_season=True,
        ),
        "acc_season_3pct": insert_live_record(
            ACC_SEASON_3PCT_RECORDS,
            {"player": "Paul McNeil Jr.", "school": "NC State", "season": season_label, "val": fg3_pct},
            top_n=5,
            dedupe_same_season=True,
        ),
    }
    records["ncsu_season_3pm"]["pace_32g"] = pace_32
    records["ncsu_season_3pm"]["pace_34g"] = pace_34
    records["ncsu_season_3pa"]["pace_32g"] = pace_3pa_32
    records["acc_season_3pm"]["pace_32g"] = pace_32
    records["acc_season_3pm"]["pace_34g"] = pace_34
    records["acc_season_3pm"]["ncaa_record_val"] = 162
    records["acc_season_3pm"]["ncaa_record_holders"] = "Stephen Curry (2007-08) & Darius McGhee (2022-23)"

    # Clean leaderboard output (strip internal mcneil_row)
    ncaa_out = {}
    acc_out = {}
    top10_highlights = []

    def fmt_val(v, fmt):
        if v is None:
            return "—"
        if fmt == "int":
            return str(int(round(v)))
        if fmt == "pct1":
            return f"{v:.1f}%"
        return f"{v:.1f}"

    for spec in MCNEIL_LEADERBOARD_SPECS:
        k = spec["key"]
        n_b = ncaa_boards.get(k) or {}
        a_b = acc_boards.get(k) or {}

        ncaa_out[k] = {
            "label": spec["label"],
            "short_label": spec["short_label"],
            "fmt": spec["fmt"],
            "mcneil_rank": n_b.get("mcneil_rank"),
            "mcneil_val": n_b.get("mcneil_val"),
            "leaders": n_b.get("leaders") or [],
        }
        acc_out[k] = {
            "label": spec["label"],
            "short_label": spec["short_label"],
            "fmt": spec["fmt"],
            "mcneil_rank": a_b.get("mcneil_rank"),
            "mcneil_val": a_b.get("mcneil_val"),
            "leaders": a_b.get("leaders") or [],
        }

        if n_b.get("mcneil_rank") is not None and n_b["mcneil_rank"] <= 10:
            top10_highlights.append({
                "scope": "NCAA D1",
                "key": k,
                "label": spec["label"],
                "rank": n_b["mcneil_rank"],
                "value": fmt_val(n_b.get("mcneil_val"), spec["fmt"]),
            })
        if a_b.get("mcneil_rank") is not None and a_b["mcneil_rank"] <= 10:
            top10_highlights.append({
                "scope": "ACC",
                "key": k,
                "label": spec["label"],
                "rank": a_b["mcneil_rank"],
                "value": fmt_val(a_b.get("mcneil_val"), spec["fmt"]),
            })

    # Add NC State all-time single-season & career Top-10 highlights automatically
    record_highlight_specs = [
        ("NC State Season", "ncsu_season_3pm", "Single-Season 3PM", "int"),
        ("NC State Season", "ncsu_season_3pa", "Single-Season 3PA", "int"),
        ("NC State Season", "ncsu_season_3pct", "Single-Season 3P%", "pct1"),
        ("NC State Career", "ncsu_career_3pm", "Career 3PM", "int"),
        ("NC State Career", "ncsu_career_3pa", "Career 3PA", "int"),
        ("NC State Career", "ncsu_career_3pct", "Career 3P%", "pct1"),
    ]
    for scope, rkey, lbl, fmt in record_highlight_specs:
        r_obj = records[rkey]
        if r_obj["live_rank"] is not None and r_obj["live_rank"] <= 10:
            top10_highlights.append({
                "scope": scope,
                "key": rkey,
                "label": lbl,
                "rank": r_obj["live_rank"],
                "value": fmt_val(r_obj["live_val"], fmt),
            })

    # Always include his #1 NC State / T-#1 ACC single-game 3PM record
    top10_highlights.append({
        "scope": "NC State / ACC",
        "key": "ncsu_single_game_3pm",
        "label": "Single-Game 3PM Record",
        "rank": 1,
        "value": "11 (vs. Texas Southern)",
    })

    top10_highlights.sort(key=lambda x: (x["rank"], x["scope"]))

    now_iso = datetime.now(timezone.utc).isoformat()
    return {
        "updated_at": now_iso,
        "season": season,
        "season_label": season_label,
        "player": {
            "name": "Paul McNeil Jr.",
            "team": "NC State",
            "team_id": "152",
            "athlete_id": athlete_id,
            "headshot_url": f"https://a.espncdn.com/i/headshots/mens-college-basketball/players/full/{athlete_id}.png" if athlete_id else None,
            "class": "Jr.",
        },
        "season_stats": {
            "gp": gp,
            "fg3m": fg3m,
            "fg3a": fg3a,
            "fg3_pg": fg3_pg,
            "fg3a_pg": fg3a_pg,
            "fg3_pct": fg3_pct,
            "ppg": ppg,
            "pts": pts,
            "fga": fga,
            "three_pt_rate": three_pt_rate,
            "three_pt_pts_share": three_pt_pts_share,
            "games_5plus_3pm": games_5plus,
            "games_3plus_3pm": games_3plus,
            "last5": last5_split,
            "pace_32g_3pm": pace_32,
            "pace_34g_3pm": pace_34,
        },
        "career_stats": {
            "gp": career_gp,
            "fg3m": career_3m,
            "fg3a": career_3a,
            "fg3_pct": career_3pct,
            "seasons": MCNEIL_PRIOR_SEASONS + [
                {"season": season_label, "class": "Jr.", "gp": gp, "fg3m": fg3m, "fg3a": fg3a, "fg3_pct": fg3_pct}
            ],
        },
        "top10_highlights": top10_highlights,
        "ncaa_leaderboards": ncaa_out,
        "acc_leaderboards": acc_out,
        "ncsu_records": records,
        "game_log": game_log,
    }


def load_existing_mcneil_from_trackers():
    """Load previously saved Paul McNeil Jr. payload from trackers.json as fallback."""
    try:
        with open(TRACKERS_FILE, "r", encoding="utf-8") as f:
            tr = json.load(f)
        for item in (tr.get("teams") or {}).get("ncsu") or []:
            if item.get("id") == "mcneil_3pt" and isinstance(item.get("data"), dict):
                return item["data"]
    except Exception:
        pass
    return {}


def update_mcneil(season: int):
    """Fetch live Paul McNeil Jr. 3PT stats, NCAA/ACC leaderboards, and return payload for trackers.json."""
    existing_payload = load_existing_mcneil_from_trackers()

    print("[mcneil] Fetching NCAA D1 & ACC 3-point leaderboards + Paul McNeil Jr. stats...")
    athlete_id = find_mcneil_athlete_id()
    ncaa_boards = {}
    acc_boards = {}
    success_count = 0

    # Pull top 250 D1 volume 3-point shooters (3 pages sorted by total 3PM) + top 100 by total 3PA.
    # This cleanly excludes 1-game non-D1 exhibition opponents while covering 100% of NCAA-qualified
    # D1 3-point shooters (>= 2.5 3PM/G).
    ncaa_pool_by_id = {}
    for sort_p, pages in [
        ("offensive.threePointFieldGoalsMade:desc", (1, 2, 3)),
        ("offensive.threePointFieldGoalsAttempted:desc", (1,)),
    ]:
        for pg in pages:
            try:
                raw = fetch_espn_byathlete(sort_p, limit=100, page=pg)
                parsed = parse_espn_byathlete_response(raw, "threePointFieldGoalsMade", top_n=100)
                for row in parsed["leaders"]:
                    key_id = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
                    ncaa_pool_by_id[key_id] = row
                    if not athlete_id and is_mcneil_name(row.get("name") or ""):
                        athlete_id = row.get("athlete_id")
                success_count += 1
            except Exception as e:
                print(f"[mcneil] WARNING: NCAA pool ({sort_p} p{pg}) failed: {e}", file=sys.stderr)
            time.sleep(0.3)

    acc_pool_by_id = {}
    try:
        raw_acc = fetch_espn_byathlete("offensive.threePointFieldGoalsMade:desc", limit=100, page=1, conference="2")
        parsed_acc = parse_espn_byathlete_response(raw_acc, "threePointFieldGoalsMade", top_n=100)
        for row in parsed_acc["leaders"]:
            key_id = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
            acc_pool_by_id[key_id] = row
            if not athlete_id and is_mcneil_name(row.get("name") or ""):
                athlete_id = row.get("athlete_id")
        success_count += 1
    except Exception as e:
        print(f"[mcneil] WARNING: ACC pool fetch failed: {e}", file=sys.stderr)

    if ncaa_pool_by_id:
        ncaa_boards = build_ranked_boards_from_pool(list(ncaa_pool_by_id.values()), top_n=15, pct_min_3pm_pg=2.5)
    if acc_pool_by_id:
        acc_boards = build_ranked_boards_from_pool(list(acc_pool_by_id.values()), top_n=10, pct_min_3pm_pg=2.5)

    game_log = []
    if athlete_id:
        try:
            raw_gl = json.loads(http_get_text(f"{ESPN_COMMON_V3}/athletes/{athlete_id}/gamelog", timeout=20))
            game_log = parse_espn_gamelog(raw_gl)
            print(f"[mcneil] Loaded {len(game_log)} games from ESPN gamelog (athlete_id={athlete_id})")
        except Exception as e:
            print(f"[mcneil] WARNING: Gamelog fetch failed: {e}", file=sys.stderr)

    if success_count == 0 and not game_log:
        print("[mcneil] All live fetches failed; keeping existing McNeil data from trackers.json.")
        return existing_payload or None

    payload = build_mcneil_payload(season, athlete_id, ncaa_boards, acc_boards, game_log)
    print(f"[mcneil] Built live McNeil payload ({len(payload['top10_highlights'])} Top-10 3PT highlights)")
    return payload


# ------------------------------------------------------------------------------
# Unified 5-Storyline Trackers (Team-Scoped: NCSU 2 + CLT 3) -> trackers.json
# ------------------------------------------------------------------------------
def find_roster_athlete_id(team_id: str, keyword: str):
    """Resolve an athlete's ESPN ID from a team's live roster by last-name keyword."""
    try:
        roster = http_get_espn_json(f"/teams/{team_id}/roster")
        kw = normalize_key(keyword)
        for a in roster.get("athletes") or []:
            nm = normalize_key(a.get("displayName") or a.get("fullName") or "")
            if kw in nm:
                return str(a.get("id"))
    except Exception as e:
        print(f"[trackers] WARNING: Roster lookup ({team_id}, {keyword}) failed: {e}", file=sys.stderr)
    return None


def fetch_athlete_gamelog(athlete_id: str):
    if not athlete_id:
        return []
    try:
        raw_gl = json.loads(http_get_text(f"{ESPN_COMMON_V3}/athletes/{athlete_id}/gamelog", timeout=20))
        return parse_espn_gamelog(raw_gl)
    except Exception as e:
        print(f"[trackers] WARNING: Gamelog fetch ({athlete_id}) failed: {e}", file=sys.stderr)
        return []


def fetch_espn_byteam(sort_param: str, limit: int = 100, page: int = 1, conference: str = None):
    qs = f"region=us&lang=en&contentorigin=espn&page={page}&limit={limit}&sort={sort_param}"
    if conference:
        qs += f"&conference={conference}"
    url = f"{ESPN_COMMON_V3}/statistics/byteam?{qs}"
    return json.loads(http_get_text(url, timeout=20))


def parse_espn_byteam_response(data):
    """Parse ESPN statistics/byteam JSON into clean team stat rows (team-only, not opponent)."""
    cat_maps = {}
    for cat in data.get("categories") or []:
        cname = cat.get("name")
        names = cat.get("names") or []
        if cname and names and cname not in cat_maps:
            cat_maps[cname] = {n: i for i, n in enumerate(names)}

    def extract_stats(row):
        flat = {}
        seen = set()
        for c in row.get("categories") or []:
            cname = c.get("name")
            # ESPN returns duplicate category blocks: 1st = team, 2nd = opponent; skip opponent & differential.
            if not cname or cname in seen or cname == "differential":
                continue
            seen.add(cname)
            totals = c.get("totals") or []
            idx_map = cat_maps.get(cname) or {}
            for k, i in idx_map.items():
                if i < len(totals):
                    flat[k] = totals[i]
        return flat

    rows = []
    for row in data.get("teams") or []:
        t = row.get("team") or {}
        tid = str(t.get("id") or "")
        name = t.get("shortDisplayName") or t.get("displayName") or ""
        abbr = t.get("abbreviation") or name[:4].upper()
        st = extract_stats(row)
        rows.append({
            "team_id": tid,
            "name": name,
            "abbr": abbr,
            "gp": parse_int(st.get("gamesPlayed")),
            "fg3_pct": parse_float(st.get("threePointFieldGoalPct")),
            "fg_pct": parse_float(st.get("fieldGoalPct")),
            "ft_pct": parse_float(st.get("freeThrowPct")),
            "ppg": parse_float(st.get("avgPoints")),
            "fg3_pg": parse_float(st.get("avgThreePointFieldGoalsMade")),
            "fg3a_pg": parse_float(st.get("avgThreePointFieldGoalsAttempted")),
            "fg3m": parse_int(st.get("threePointFieldGoalsMade")),
            "fg3a": parse_int(st.get("threePointFieldGoalsAttempted")),
        })
    return rows


def rank_qualified_pool(pool: list, metric_fn, tie_fn=None, extra_filter=None, top_n: int = 10, target_fn=None):
    """Filter out 1-game non-D1 exhibition teams/players and compute competition ranks."""
    max_gp = max((r.get("gp") or 0) for r in pool) if pool else 0
    min_gp = max(5, int(round(max_gp * 0.55))) if max_gp >= 8 else max(1, max_gp - 1)
    elig = [r for r in pool if (r.get("gp") or 0) >= min_gp]
    if extra_filter:
        elig = [r for r in elig if extra_filter(r)]
    elig = [r for r in elig if metric_fn(r) is not None]
    elig.sort(key=lambda r: (metric_fn(r), tie_fn(r) if tie_fn else 0), reverse=True)

    leaders = []
    target_rank = None
    target_row = None
    prev_val = None
    cur_rank = 0
    for idx, r in enumerate(elig, start=1):
        v = metric_fn(r)
        if v != prev_val:
            cur_rank = idx
            prev_val = v
        rc = dict(r)
        rc["rank"] = cur_rank
        rc["val"] = v
        if len(leaders) < top_n:
            leaders.append(rc)
        if target_fn and target_fn(r):
            target_rank = cur_rank
            target_row = rc
    return {
        "rank": target_rank,
        "val": target_row["val"] if target_row else None,
        "row": target_row,
        "leaders": leaders,
        "sample_size": len(elig),
    }


def build_edmead_tracker(season: int):
    """NC State #2: Preston Edmead Assist-to-Turnover Ratio tracker."""
    print("[trackers] Fetching Preston Edmead (NC State) A/TO data...")
    athlete_id = find_roster_athlete_id("152", "edmead")

    d1_pool = {}
    for pg in (1, 2, 3):
        try:
            raw = fetch_espn_byathlete("offensive.assists:desc", limit=100, page=pg)
            for row in parse_espn_byathlete_response(raw, "assists", top_n=100)["leaders"]:
                kid = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
                d1_pool[kid] = row
        except Exception as e:
            print(f"[trackers] WARNING: Edmead D1 pool p{pg} failed: {e}", file=sys.stderr)
        time.sleep(0.25)

    acc_pool = {}
    try:
        raw_acc = fetch_espn_byathlete("offensive.assists:desc", limit=100, page=1, conference="2")
        for row in parse_espn_byathlete_response(raw_acc, "assists", top_n=100)["leaders"]:
            kid = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
            acc_pool[kid] = row
            if not athlete_id and "edmead" in normalize_key(row.get("name") or ""):
                athlete_id = row.get("athlete_id")
    except Exception as e:
        print(f"[trackers] WARNING: Edmead ACC pool failed: {e}", file=sys.stderr)

    is_edmead = lambda r: "edmead" in normalize_key(r.get("name") or "")
    qual_ato = lambda r: (r.get("apg") or 0) >= 3.0 and (r.get("to") or 0) > 0

    d1_ato = rank_qualified_pool(list(d1_pool.values()), lambda r: r.get("ato"), lambda r: r.get("ast") or 0, qual_ato, top_n=10, target_fn=is_edmead)
    acc_ato = rank_qualified_pool(list(acc_pool.values()), lambda r: r.get("ato"), lambda r: r.get("ast") or 0, qual_ato, top_n=10, target_fn=is_edmead)

    game_log = fetch_athlete_gamelog(athlete_id)
    row = acc_ato.get("row") or d1_ato.get("row") or {}
    gp = row.get("gp") or len(game_log)
    ast = row.get("ast") if row.get("ast") is not None else sum(g.get("ast") or 0 for g in game_log)
    to = row.get("to") if row.get("to") is not None else sum(g.get("to") or 0 for g in game_log)
    ato = row.get("ato") if row.get("ato") is not None else (round(ast / float(to), 2) if to else None)
    apg = row.get("apg") if row.get("apg") is not None else (round(ast / float(gp), 1) if gp else None)
    ppg = row.get("ppg")

    return {
        "id": "edmead_ato",
        "team": "ncsu",
        "kicker": "ACC Ball-Security Watch",
        "title": "Preston Edmead — Assist-to-Turnover Ratio",
        "short_title": "ACC Qualified A/TO Leaderboard",
        "player": {"name": "Preston Edmead", "number": "#0", "class": "So.", "pos": "G", "athlete_id": athlete_id, "headshot_url": f"https://a.espncdn.com/i/headshots/mens-college-basketball/players/full/{athlete_id}.png" if athlete_id else None},
        "season_stats": {
            "gp": gp,
            "ast": ast,
            "to": to,
            "ato": ato,
            "apg": apg,
            "ppg": ppg,
            "acc_rank": acc_ato.get("rank"),
            "d1_rank": d1_ato.get("rank"),
        },
        "acc_leaderboard": acc_ato.get("leaders") or [],
        "d1_leaderboard": d1_ato.get("leaders") or [],
        "game_log": game_log,
    }


def build_tillery_tracker(season: int):
    """Charlotte #1: Keyshuan Tillery AAC Scoring Race tracker."""
    print("[trackers] Fetching Keyshuan Tillery (Charlotte) PPG data...")
    athlete_id = find_roster_athlete_id("2429", "tillery")

    d1_pool = {}
    for pg in (1, 2, 3):
        try:
            raw = fetch_espn_byathlete("offensive.avgPoints:desc", limit=100, page=pg)
            for row in parse_espn_byathlete_response(raw, "avgPoints", top_n=100)["leaders"]:
                kid = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
                d1_pool[kid] = row
        except Exception as e:
            print(f"[trackers] WARNING: Tillery D1 pool p{pg} failed: {e}", file=sys.stderr)
        time.sleep(0.25)

    aac_pool = {}
    try:
        raw_aac = fetch_espn_byathlete("offensive.avgPoints:desc", limit=100, page=1, conference="62")
        for row in parse_espn_byathlete_response(raw_aac, "avgPoints", top_n=100)["leaders"]:
            kid = row.get("athlete_id") or f"{row.get('name')}|{row.get('team')}"
            aac_pool[kid] = row
            if not athlete_id and "tillery" in normalize_key(row.get("name") or ""):
                athlete_id = row.get("athlete_id")
    except Exception as e:
        print(f"[trackers] WARNING: Tillery AAC pool failed: {e}", file=sys.stderr)

    is_tillery = lambda r: "tillery" in normalize_key(r.get("name") or "")
    d1_ppg = rank_qualified_pool(list(d1_pool.values()), lambda r: r.get("ppg"), lambda r: r.get("pts") or 0, None, top_n=10, target_fn=is_tillery)
    aac_ppg = rank_qualified_pool(list(aac_pool.values()), lambda r: r.get("ppg"), lambda r: r.get("pts") or 0, None, top_n=10, target_fn=is_tillery)

    game_log = fetch_athlete_gamelog(athlete_id)
    row = aac_ppg.get("row") or d1_ppg.get("row") or {}
    gp = row.get("gp") or len(game_log)
    pts = row.get("pts") if row.get("pts") is not None else sum(g.get("pts") or 0 for g in game_log)
    ppg = row.get("ppg") if row.get("ppg") is not None else (round(pts / float(gp), 1) if gp else None)
    pace_32 = round(ppg * 32) if ppg else None

    return {
        "id": "tillery_ppg",
        "team": "clt",
        "kicker": "AAC Scoring Title Chase",
        "title": "Keyshuan Tillery — AAC Scoring Race",
        "short_title": "AAC Scoring Leaderboard (PPG)",
        "player": {"name": "Keyshuan Tillery", "number": "#11", "class": "So.", "pos": "G", "athlete_id": athlete_id, "headshot_url": f"https://a.espncdn.com/i/headshots/mens-college-basketball/players/full/{athlete_id}.png" if athlete_id else None},
        "season_stats": {
            "gp": gp,
            "pts": pts,
            "ppg": ppg,
            "fg_pct": row.get("fg_pct"),
            "fg3_pct": row.get("fg3_pct"),
            "ft_pct": row.get("ft_pct"),
            "apg": row.get("apg"),
            "pace_32g_pts": pace_32,
            "aac_rank": aac_ppg.get("rank"),
            "d1_rank": d1_ppg.get("rank"),
        },
        "aac_leaderboard": aac_ppg.get("leaders") or [],
        "d1_leaderboard": d1_ppg.get("leaders") or [],
        "game_log": game_log,
    }


def build_clt_team_3pt_tracker(season: int):
    """Charlotte #2: Charlotte 49ers Team 3P% National Efficiency tracker."""
    print("[trackers] Fetching Charlotte 49ers Team 3P% D1 & AAC leaderboards...")
    d1_teams = {}
    for pg in (1, 2, 3):
        try:
            raw = fetch_espn_byteam("offensive.threePointFieldGoalPct:desc", limit=100, page=pg)
            for row in parse_espn_byteam_response(raw):
                if row["team_id"]:
                    d1_teams[row["team_id"]] = row
        except Exception as e:
            print(f"[trackers] WARNING: Team 3P% D1 p{pg} failed: {e}", file=sys.stderr)
        time.sleep(0.25)

    aac_teams = {}
    try:
        raw_aac = fetch_espn_byteam("offensive.threePointFieldGoalPct:desc", limit=50, page=1, conference="62")
        for row in parse_espn_byteam_response(raw_aac):
            if row["team_id"]:
                aac_teams[row["team_id"]] = row
    except Exception as e:
        print(f"[trackers] WARNING: Team 3P% AAC failed: {e}", file=sys.stderr)

    is_clt = lambda r: str(r.get("team_id")) == "2429"
    d1_3p = rank_qualified_pool(list(d1_teams.values()), lambda r: r.get("fg3_pct"), lambda r: r.get("fg3_pg") or 0, None, top_n=15, target_fn=is_clt)
    aac_3p = rank_qualified_pool(list(aac_teams.values()), lambda r: r.get("fg3_pct"), lambda r: r.get("fg3_pg") or 0, None, top_n=14, target_fn=is_clt)

    # Top Charlotte individual 3-point shooters from AAC byathlete pool
    clt_shooters = []
    try:
        raw_sh = fetch_espn_byathlete("offensive.threePointFieldGoalsMade:desc", limit=100, page=1, conference="62")
        for r in parse_espn_byathlete_response(raw_sh, "threePointFieldGoalsMade", top_n=100)["leaders"]:
            if str(r.get("team_id")) == "2429" and (r.get("fg3a") or 0) >= 15:
                clt_shooters.append({
                    "name": r["name"],
                    "fg3m": r["fg3m"],
                    "fg3a": r["fg3a"],
                    "fg3_pct": r["fg3_pct"],
                    "fg3_pg": r["fg3_pg"],
                })
        clt_shooters.sort(key=lambda x: (x.get("fg3_pct") or 0, x.get("fg3m") or 0), reverse=True)
    except Exception as e:
        print(f"[trackers] WARNING: CLT shooters lookup failed: {e}", file=sys.stderr)

    clt_row = d1_3p.get("row") or aac_3p.get("row") or {}
    return {
        "id": "clt_team_3pt",
        "team": "clt",
        "kicker": "National Perimeter Efficiency",
        "title": "Charlotte 49ers — Team 3-Point Efficiency",
        "short_title": "AAC Team 3P% Leaderboard",
        "season_stats": {
            "gp": clt_row.get("gp"),
            "fg3_pct": clt_row.get("fg3_pct"),
            "fg_pct": clt_row.get("fg_pct"),
            "ft_pct": clt_row.get("ft_pct"),
            "ppg": clt_row.get("ppg"),
            "fg3_pg": clt_row.get("fg3_pg"),
            "d1_rank": d1_3p.get("rank"),
            "aac_rank": aac_3p.get("rank"),
        },
        "aac_leaderboard": aac_3p.get("leaders") or [],
        "d1_leaderboard": d1_3p.get("leaders") or [],
        "team_shooters": clt_shooters[:6],
    }


def build_clt_win_streak_tracker(season: int):
    """Charlotte #3: Active Win Streak & Program Record Chase (vs. 16G All-Time D1 & 11G Halton)."""
    print("[trackers] Computing Charlotte 49ers Active Win Streak from ESPN schedule...")
    games = fetch_espn_team_schedule("2429")
    finals = [g for g in games if g.get("state") == "final" and g["home"]["score"] is not None and g["away"]["score"] is not None]
    finals.sort(key=lambda g: g.get("dateISO") or "")

    played = []
    wins = 0
    losses = 0
    for g in finals:
        is_home = g["home"]["id"] == "2429"
        clt_side = g["home"] if is_home else g["away"]
        opp_side = g["away"] if is_home else g["home"]
        won = clt_side["score"] > opp_side["score"]
        margin = clt_side["score"] - opp_side["score"]
        if won:
            wins += 1
        else:
            losses += 1
        loc = "N" if g.get("neutral") else ("H" if is_home else "A")
        played.append({
            "date": (g.get("dateISO") or "")[:10],
            "opponent": opp_side["name"],
            "loc": loc,
            "clt_score": clt_side["score"],
            "opp_score": opp_side["score"],
            "margin": margin,
            "won": won,
            "result": f"{'W' if won else 'L'} {clt_side['score']}-{opp_side['score']}",
        })

    # Active overall win streak
    streak_games = []
    for g in reversed(played):
        if g["won"]:
            streak_games.append(g)
        else:
            break
    streak_games.reverse()

    # Active home win streak (Halton Arena)
    home_streak_games = []
    for g in reversed(played):
        if g["loc"] == "H":
            if g["won"]:
                home_streak_games.append(g)
            else:
                break
    home_streak_games.reverse()
    home_streak = len(home_streak_games)
    home_avg_margin = round(sum(g["margin"] for g in home_streak_games) / float(home_streak), 1) if home_streak_games else 0.0

    avg_margin = round(sum(g["margin"] for g in streak_games) / float(len(streak_games)), 1) if streak_games else 0.0
    streak_len = len(streak_games)

    program_records = [
        {"label": "1974-75 (All-Time D1)", "val": 16, "is_live": False, "note": "23-3 (.885) under Bill Foster; North Texas State through Walsh"},
        {"label": "1976-77 (Final Four Run)", "val": 13, "is_live": False, "note": "27-4 Sun Belt champions; streak ran into 1977 Final Four"},
        {"label": "2026-27 (Active Streak)", "val": streak_len, "is_live": True, "note": f"Longest overall streak in 35 years (+{avg_margin} avg margin)"},
        {"label": "1991-92 (35-Yr Benchmark)", "val": 10, "is_live": False, "note": "NCAA Tournament squad; prior 10-game overall mark"},
        {"label": "2023-24 (AAC Conf. Streak)", "val": 8, "is_live": False, "note": "Program-record 8-game conference winning streak"},
    ]
    program_records.sort(key=lambda x: (x["val"], 1 if x["is_live"] else 0), reverse=True)

    return {
        "id": "clt_win_streak",
        "team": "clt",
        "kicker": "Program Record Chase",
        "title": "Charlotte 49ers — Active Win Streak",
        "short_title": "Active Win Streak Watch",
        "season_stats": {
            "record": f"{wins}-{losses}",
            "wins": wins,
            "losses": losses,
            "active_streak": streak_len,
            "home_streak": home_streak,
            "avg_margin": avg_margin,
            "home_avg_margin": home_avg_margin,
            "d1_record": 16,
            "halton_record": 11,
            "to_tie_d1": max(0, 16 - streak_len),
            "to_tie_halton": max(0, 11 - home_streak),
        },
        "program_records": program_records,
        "streak_games": streak_games,
        "home_streak_games": home_streak_games,
        "all_games": played,
    }


def update_trackers(season: int, mcneil_payload=None):
    """Build unified trackers.json containing all 5 team-scoped storylines (2 NCSU + 3 CLT)."""
    if mcneil_payload is None:
        mcneil_payload = update_mcneil(season) or load_existing_mcneil_from_trackers()

    edmead = build_edmead_tracker(season)
    tillery = build_tillery_tracker(season)
    clt_3pt = build_clt_team_3pt_tracker(season)
    clt_streak = build_clt_win_streak_tracker(season)

    now_iso = datetime.now(timezone.utc).isoformat()
    season_label = f"{season - 1}-{str(season)[-2:]}"
    payload = {
        "updated_at": now_iso,
        "season": season,
        "season_label": season_label,
        "teams": {
            "ncsu": [
                {
                    "id": "mcneil_3pt",
                    "team": "ncsu",
                    "kicker": "National Storyline · NCAA D1 3-Point Chase",
                    "title": "Paul McNeil Jr. — National 3-Point Tracker",
                    "short_title": "NCAA D1 Total 3PM Leaderboard",
                    "data": mcneil_payload,
                },
                edmead,
            ],
            "clt": [
                tillery,
                clt_3pt,
                clt_streak,
            ],
        },
    }
    with open(TRACKERS_FILE, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2)
    print(f"[trackers] Saved all 5 team-scoped trackers to {TRACKERS_FILE}")


def main():
    parser = argparse.ArgumentParser(description="Update ratings.json, schedules.json, and trackers.json")
    parser.add_argument("--full", action="store_true", help="Force full-season opponent schedule sweep")
    parser.add_argument("--ratings", action="store_true", help="Update ratings.json only")
    parser.add_argument("--trackers", action="store_true", help="Update trackers.json only (all 5 storylines)")
    args = parser.parse_args()

    season = current_season_year()
    print(f"=== Hoops Dashboard Updater (Season {season}) ===")
    if args.trackers:
        mc = update_mcneil(season)
        update_trackers(season, mcneil_payload=mc)
    elif args.ratings:
        update_ratings(season)
    else:
        update_ratings(season)
        mc = update_mcneil(season)
        update_trackers(season, mcneil_payload=mc)
        update_schedules(force_full=args.full)
    print("=== Done ===")


if __name__ == "__main__":
    main()
