# The Tobacco Road Ledger — Project Architecture & Design Pattern Guide (`skill.md`)

Use this guide whenever modifying, extending, or fixing **The Tobacco Road Ledger** (`qsieredz/hoops-dashboard`), an NCAA Men's Basketball Resume & Matchday Dashboard tracking **NC State Wolfpack (`NCSU`, ESPN ID `152`, ACC)** and **Charlotte 49ers (`CLT`, ESPN ID `2429`, AAC)**.

---

## 1. Core Architecture & Mental Model

This is a **zero-build, static-first broadsheet web application** hosted on GitHub Pages (`qsieredz.github.io/hoops-dashboard`):

- **Frontend (`index.html`)**: Single self-contained HTML file with inline `<style>` and vanilla JavaScript. **No frameworks, no npm, no bundlers, no external JS libraries.**
- **Daily Data Snapshots (`*.json`)**: Pre-fetched by `update_data.py` via GitHub Actions (`.github/workflows/update-data.yml`) at 10:00 AM UTC daily and committed to `main`.
  - `ratings.json` — All ~365 D1 teams (`net`, `kp`, `tvk`, `bpi`, `sos`) + `normalized_index` for fuzzy name matching.
  - `schedules.json` — Compact full-season game events for tracked teams, opponents, and benchmarks.
  - `trackers.json` — Team-scoped Storylines Almanac data (`teams.ncsu[]`, `teams.clt[]`), including Paul McNeil Jr.'s full 3-point tracker payload.
- **Live Browser Enrichment**: On load (and every 60s when a game is live), `index.html` fetches the local JSON files and merges live ESPN public endpoints (`scoreboard`, `standings`, `rankings`, and on-demand `summary?event=<id>` for box scores).

### Repository File Map
| File | Role | Edit Policy |
| :--- | :--- | :--- |
| `index.html` | Production frontend (HTML + CSS + JS) | **Primary UI file** |
| `update_data.py` | Data scraper & JSON builder (stdlib-only Python) | **Primary data script** |
| `.github/workflows/update-data.yml` | Daily 10:00 UTC automation + `workflow_dispatch` | Update if new JSON outputs are added |
| `ratings.json`, `schedules.json`, `trackers.json` | Generated data snapshots | Regenerate via `update_data.py` (never hand-fabricate stats) |
| `README.md` | Repo docs & local run instructions | Update if CLI flags or setup change |
| `update_ratings.py`, `classic_dashboard.html`, `hoops_dashboard.html`, `hoops_local*`, `design_options/` | **Legacy / archive files** | **Do not edit or reference** |

---

## 2. Visual Design System — "Vintage Sports Almanac"

The aesthetic is a **warm print newspaper / sports almanac** (inspired by classic broadsheets and WSJ data graphics) — **never** generic SaaS cards, neon accents, heavy rounded corners, or drop-shadow dashboards.

### 2.1 Color Tokens (`:root` in `index.html`)
Always use CSS custom properties; do not invent arbitrary colors:

| Token | Value | Usage |
| :--- | :--- | :--- |
| `--paper` | `#FAF8F4` | Page background (warm newsprint) |
| `--paper-card` | `#FFFFFF` | Cards, panels, active pills, tables |
| `--paper-tint` | `#F2EFE9` | Table headers, subtle highlights, hover states |
| `--paper-hover` | `#EDE9E0` | Sortable header hover / active sort |
| `--ink` | `#141413` | Primary text, heavy `2px`–`3px` section rules |
| `--ink-secondary` | `#4A4945` | Subheadings, secondary labels, table metadata |
| `--ink-muted` | `#5E5B55` | Muted metadata (WCAG AA safe on `--paper` and `#FFFFFF`) |
| `--rule` / `--rule-strong` / `--rule-heavy` | `#DEDAD0` / `#C4BFB3` / `#141413` | Hairline borders, control borders, editorial dividers |
| `--ncsu` / `--clt` | `#B91C1C` / `#065F46` | Program brand colors; `--accent` switches dynamically with active team |
| `--win` / `--loss` | `#15803D` / `#B91C1C` | W/L pills, win/loss scores, streak highlights |

### 2.2 Typography Rules (Strict — Zero Monospace)
Only **3 Google Fonts** are loaded via separate, clean `<link>` tags in `<head>` (`Ewert`, `Libre Baskerville` 400/700, `Libre Franklin` 100..900):
1. **Masthead only (`.mast-title`)**: `'Ewert'` (`font-weight: 400`, `34px` desktop / `22px` mobile). Do not use `Ewert` anywhere else.
2. **Editorial Headlines & KPI Numbers (`--serif`)**: `'Libre Baskerville', Georgia, serif` at **Bold (`700`)** with tight tracking (`letter-spacing: -0.015em`). Because Libre Baskerville is wider than typical serifs, keep headline/KPI sizes calibrated (e.g., hero `h1` `30px`, `.rank-val` `27px`, `.wsj-headline` `26px`, `.section-head h2` `21px`).
3. **Body, Kickers, UI Controls, Tables & SVG Charts (`--sans` and `--mono`)**: `'Libre Franklin', -apple-system, BlinkMacSystemFont, 'Helvetica Neue', sans-serif`.
   - **Important:** `--mono` is intentionally mapped to `'Libre Franklin'` (not a monospace font) for visual cohesion across the broadsheet.
   - Always pair numerical columns, scores, badges, KPIs, and SVG chart text with `font-variant-numeric: tabular-nums;` so digits align vertically.
   - **Never** hardcode `ui-monospace`, `monospace`, `Courier`, `Newsreader`, `Source Sans 3`, or `IBM Plex Mono` in CSS or inline SVG `<text>` attributes.

### 2.3 Signature Component Patterns
- **Sticky Masthead + Sub-Bar (`.subbar-sticky`)**: `<header class="masthead">` and `.subbar` live together inside `.subbar-sticky` (`position: sticky; top: 0; z-index: 90;`).
- **Selection Pills (`.prog-btn` & `.wsj-story-pill`)**:
  - **Inactive:** Transparent background, `1px solid var(--rule)`, `--ink-secondary` text.
  - **Hover:** `--paper-tint` background, `--ink` text.
  - **Active:** `--paper-card` (white) background, `border-color: var(--accent)`, `box-shadow: inset 3px 0 0 0 var(--accent)` (left accent stripe), `--ink` text, `font-weight: 600`, colored `.dot` indicator, and `·` separator before the stat/rank badge.
  - **Anti-pattern:** Do **not** style active team or storyline selector pills as solid black bars.
- **Broadsheet Borders & Density**: Use `border-top: 2px solid var(--ink)` or `3px solid var(--ink)` to anchor major sections and panels, `1px solid var(--rule)` for internal dividers, and `0px`–`4px` max border-radius.
- **Feed Slot Toggle (`.marquee-toggle`)**: In the right briefing column on the Feed tab, `Storyline Watch` is tucked behind `Next Marquee Fixture` via a compact 2-button toggle (`STORYLINE_STATE.feedSlotMode = 'fixture' | 'storylines'`, default `'fixture'`).
- **Storylines Almanac (`.wsj-almanac`)**:
  - Top switcher bar (`.wsj-switcher`) with team-scoped pills + dynamic `Storylines (N)` count in the main nav (`#navStorylinesTab`).
  - Header (`.wsj-mast`) with kicker, headline, deck, and `68×68` portrait box (`.wsj-portrait`) rendered via `getEspnHeadshotUrl(playerObj, fallbackAthleteId)` for players or ESPN team logos (`logoImg` / `wsj-team-emblem`) for team trackers, with an automatic monogram fallback on image error.
  - 5-column KPI strip (`.wsj-kpi-strip`), followed by a 2-column panel grid (`.wsj-grid`).
  - Long leaderboards show **Top 5 by default** with a full-width `"See more (Top 10)"` / `"Show top 5"` toggle button (`renderExpandToggleBtn`).
  - Record/milestone progress boxes (`.wsj-milestone-clickable`) open the shared `#gameModal` via `openStorylineModal(title, bodyHtml)`.

---

## 3. Frontend JavaScript Architecture (`index.html`)

The inline `<script>` is organized into numbered sections (`0` through `10`). Follow these conventions when making edits:

1. **Single Source of Truth State**:
   - `PRIMARY_COLORS` — Static config for `NCSU` and `CLT` (ESPN IDs, conference names, brand hex/tint, rivals, shared benchmarks).
   - `state` — Active team/tab, filters (`filter`, `quadFilter`, `schedQuadFilter`, `windowMode`, `bigOppCutoff`, `sortBy`, `sortDir`), loaded ratings/schedules/standings/Top 25, derived `profiles`, and `summaryCache`.
   - `STORYLINE_STATE` — `feedSlotMode`, `activeIdByTeam`, and `expandedBoards`.
2. **Unidirectional Render Cycle**:
   - Mutate `state` or `STORYLINE_STATE`, then call `renderAll()` (for team/data changes) or `renderViewport()` (for tab/filter/sort/expand changes).
   - Keep `writeUrlState()` in sync when changing `activeTeam` or `activeTab` (`?team=NCSU&tab=feed`).
3. **Multi-Team Game Perspective & Priority (`rebuildDerivedModel`)**:
   - When a game involves two teams the active program cares about (and isn't the active program's own game), the focal team (controlling Site, Quad, Opp NET/KP/TVK, W/L pill, and Context badge) is chosen in strict `REL_PRIORITY` order:
     1. `Our Game` (0)
     2. `Past Victory` (1)
     3. `Past Loss` (2)
     4. `Future Opponent` (3)
     5. `Rival` (4)
     6. `Top 25 Upset` / `Top 25 Loss` (5)
   - **Tie-breaker:** Same priority → higher-ranked team (lower NET, then KenPom, then Torvik; home team breaks exact ties).
   - **Upset / Top 25 Loss (Lowest Priority):** Live/final games where an AP Top 25 team loses/trails or a 45+ rank upset occurs only take focal perspective, underline, and badge when neither team has a higher-priority relationship (`Our Game`, `Past Victory`, `Past Loss`, `Future Opponent`, or `Rival`); `g.upset` remains `true` so the `Top 25 / Upsets` filter still surfaces them.
   - **Both teams still get underlined** in the Matchup column (`careStyleById`).
4. **NCAA Quadrant Calculation (`computeQuad`)**:
   - Home (`H`): Q1 ≤ 30, Q2 ≤ 75, Q3 ≤ 160, Q4 > 160
   - Neutral (`N`): Q1 ≤ 50, Q2 ≤ 100, Q3 ≤ 200, Q4 > 200
   - Away (`A`): Q1 ≤ 75, Q2 ≤ 135, Q3 ≤ 240, Q4 > 240
   - Games within `±5` NET spots of a cutoff display a hoverable `▲` boundary indicator (`isNearQuadBoundary`).
5. **Security & DOM Safety**:
   - Always escape dynamic strings with `escHtml()` before injecting into template HTML.
   - Reuse `#gameModal` + `closeModal()` (which restores focus to `lastFocusedEl` and traps `Tab` / handles `Escape`).

---

## 4. Data Pipeline (`update_data.py` & GitHub Actions)

### 4.1 Python Constraints (Mandatory)
- **Target Runtime:** Python **3.8.8+** locally and Python **3.12** in GitHub Actions.
- **Standard Library Only:** Use only stdlib modules (`argparse`, `datetime`, `html.parser`, `json`, `re`, `sys`, `time`, `urllib.request`, `urllib.error`). **Never** add `requests`, `beautifulsoup4`, `pandas`, or third-party pip packages.
- **3.8 Syntax Safety:** Do not use Python 3.10+ union type annotations (`str | None`) or `match/case`.

### 4.2 CLI Modes
```bash
python3 update_data.py            # Default (used by daily GitHub Action): updates all 3 JSON files
python3 update_data.py --full     # Full-season opponent schedule sweep + all 3 JSON files
python3 update_data.py --ratings  # ratings.json only
python3 update_data.py --trackers # trackers.json only (all 5 storylines)
```

### 4.3 GitHub Actions vs. GitHub Pages
- `.github/workflows/update-data.yml` (`Daily Hoops Data Update`) runs `python3 update_data.py` at 10:00 AM UTC and stages `ratings.json schedules.json trackers.json`.
- `pages build and deployment` is GitHub's built-in publisher — it deploys whatever is on `main` whenever commits land, and does **not** run `update_data.py`.

---

## 5. Recipe: How to Add a New Storyline Tracker

1. **Backend (`update_data.py`)**:
   - Add a `build_<slug>_tracker(season: int)` function returning `{ "id": "<slug>", "team": "ncsu"|"clt", "kicker": "...", "title": "...", "short_title": "...", "player": { ..., "headshot_url": "..." }, "season_stats": {...}, ... }`.
   - Append it to `payload["teams"]["ncsu"]` or `payload["teams"]["clt"]` inside `update_trackers()`.
   - Run `python3 update_data.py --trackers` to regenerate `trackers.json`.
2. **Frontend (`index.html`)**:
   - Add a compact preview branch in `renderFeedStorylinesPreview(teamCode)` for the Feed slot toggle.
   - Add a `renderWsj<Name>(s, accentHex)` function that calls `buildWsjShell({ storyId, kicker, headline, deck, imgUrl, imgAlt, imgKind, monogramTop, monogramSub, kpis, panels })`.
   - Wire `else if (active.id === '<slug>')` inside `renderStorylinesTab()` and add its short badge formatting in the `switcherHtml` map.
   - Update fallback counts only if needed (the nav tab `Storylines (N)` automatically reads `getTeamStorylines(state.activeTeam).length`).

---

## 6. Non-Negotiable Guardrails (WCAG 2.2 AA & Project Rules)

- **WCAG 2.2 Level AA Accessibility**:
  - Maintain ≥ 4.5:1 contrast for body/label text and ≥ 3:1 for large text/UI borders.
  - Every interactive element must be keyboard-accessible (`<button type="button">` preferred; if using a clickable `<div>`/`<tr>`, include `role="button" tabindex="0"`).
  - Preserve `:focus-visible` outlines, modal focus trapping + `Escape` close, `aria-pressed` / `aria-expanded` / `aria-selected` / `aria-current` states, and `@media (prefers-reduced-motion: reduce)`.
  - Minimum interactive target size: `24×24px` (prefer `32–44px` height for primary buttons/cards).
  - Every data `<table>` needs `<caption class="sr-only">` and `scope="col"` headers; every `<svg>` chart needs `role="img" focusable="false" aria-label="..."` and a `<title>` element.
- **Zero YouTube URLs**: Never add `youtube.com` or `youtu.be` links anywhere in `index.html`, `update_data.py`, or `*.json`.
- **No Fabricated Data**: Never invent stats, dates, rankings, or player records in code or JSON. If a live value is unavailable, render `'—'`.
- **Keep Temporary Previews Out of Git**: Never commit scratch mockup/preview HTML files to the repo.

---

## 7. Verification Checklist Before Finishing Any Change

Run these checks locally in the project folder before committing or pushing:

```bash
# 1. Python syntax check (must exit 0)
python3 -m py_compile update_data.py

# 2. JSON validity + zero YouTube URLs + zero hardcoded monospace fonts
python3 - << 'EOF'
import json, re
for fn in ['ratings.json', 'schedules.json', 'trackers.json']:
    with open(fn, encoding='utf-8') as f:
        raw = f.read()
    json.loads(raw)
    assert not re.search(r'youtube\.com|youtu\.be', raw, re.I), f"YouTube URL in {fn}"
with open('index.html', encoding='utf-8') as f:
    html = f.read()
assert not re.search(r'youtube\.com|youtu\.be', html, re.I), "YouTube URL in index.html"
assert 'ui-monospace' not in html, "Hardcoded monospace font in index.html"
scripts = re.findall(r'<script[^>]*>(.*?)</script>', html, re.S)
with open('/tmp/check_index.js', 'w', encoding='utf-8') as f:
    f.write('\n'.join(scripts))
print("ALL_STATIC_CHECKS_OK")
EOF

# 3. JavaScript syntax check (macOS JavaScriptCore)
/System/Library/Frameworks/JavaScriptCore.framework/Versions/A/Helpers/jsc -e "new Function(read('/tmp/check_index.js')); print('JSC_SYNTAX_OK');"
rm -f /tmp/check_index.js

# 4. Local browser smoke test (JSON fetch requires HTTP, not file://)
python3 -m http.server 8000
# Open localhost:8000 and verify both NCSU & CLT editions across all 5 tabs + mobile width (<= 920px).

# 5. Clean git status check before pushing
git status --short && git diff --check
```
