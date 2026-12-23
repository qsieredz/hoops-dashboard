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

Usage:
  python3 update_data.py           # Daily mode (updates ratings + core teams + 3-day scoreboard;
                                   # runs full opponent schedule sweep automatically on first run or Mondays)
  python3 update_data.py --full    # Force full-season sweep of all ~55 NCSU/CLT opponents now
  python3 update_data.py --ratings # Update ratings.json only (fast, ~3 seconds)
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

    # Index both datasets by normalized key so "Arizona St." and "Arizona State"
    # (or "Bethune Cookman" and "Bethune-Cookman") always collapse into one entry.
    wn_by_key = {normalize_key(name): (name, data) for name, data in wn_data.items()}
    tvk_by_key = {normalize_key(name): (name, data) for name, data in tvk_data.items()}

    merged = {}
    norm_index = {}
    all_keys = sorted(set(wn_by_key.keys()) | set(tvk_by_key.keys()))

    for key in all_keys:
        if not key:
            continue
        wn_entry = wn_by_key.get(key)
        tvk_entry = tvk_by_key.get(key)
        w = wn_entry[1] if wn_entry else {}
        t = tvk_entry[1] if tvk_entry else {}

        # Prefer Warren Nolan's display name (spells out "State" & keeps hyphens like ESPN)
        display_name = wn_entry[0] if wn_entry else tvk_entry[0]
        if display_name.endswith(" St."):
            display_name = display_name[:-4] + " State"

        merged[display_name] = {
            "net": w.get("net"),
            "kp": w.get("kp"),
            "tvk": w.get("tvk") or t.get("tvk"),
            "sos": t.get("sos"),
            "bpi": w.get("bpi"),
        }

        norm_index[key] = display_name
        norm_index[normalize_key(display_name)] = display_name
        if w.get("raw_wn"):
            norm_index[normalize_key(w["raw_wn"])] = display_name
        if t.get("raw_tvk"):
            norm_index[normalize_key(t["raw_tvk"])] = display_name

    now_iso = datetime.now(timezone.utc).isoformat()
    payload = {
        "updated_at": now_iso,
        "checked_at": now_iso,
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


def main():
    parser = argparse.ArgumentParser(description="Update ratings.json and schedules.json")
    parser.add_argument("--full", action="store_true", help="Force full-season opponent schedule sweep")
    parser.add_argument("--ratings", action="store_true", help="Update ratings.json only")
    args = parser.parse_args()

    season = current_season_year()
    print(f"=== Hoops Dashboard Updater (Season {season}) ===")
    update_ratings(season)
    if not args.ratings:
        update_schedules(force_full=args.full)
    print("=== Done ===")


if __name__ == "__main__":
    main()
