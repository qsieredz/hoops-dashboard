# NCAA Basketball Resume & Matchday Dashboard (NC State & Charlotte)

100% live, zero-hardcoded-data college basketball dashboard built to test locally first and deploy seamlessly to **GitHub Pages**.

## Live Data Architecture
- **NET, KenPom (`KP`), BartTorvik (`TVK`), SOS:** Scraped daily from **Warren Nolan** (`compare-rankings`) + **BartTorvik** into `./ratings.json` with fuzzy team-name matching.
- **Full-Season Schedules & Opponent Watchlist:** Built by `update_data.py` into `./schedules.json` (NC State, Charlotte, Rivals, and all ~55 scheduled opponents — full sweep on first run/Mondays, lightweight daily updates otherwise).
- **Live Game Scores, Standings, AP Top 25 & Box Scores:** Pulled directly in the browser from ESPN's public endpoints on load (plus 60-second auto-refresh when games are live).

## Test Locally First (2 Steps)
1. Unzip into a folder, open a terminal there, and run the updater once to populate live `ratings.json` (Warren Nolan + BartTorvik) and `schedules.json` (all NCSU, CLT, rival, and opponent games — takes ~1 minute on the first full run):
   ```bash
   python3 update_data.py --full
   ```
   *(Want a quick 5-second test first? Run `python3 update_data.py --ratings` to grab live NET/KP/TVK immediately — the browser still pulls NCSU, CLT, rivals, and live scores directly from ESPN.)*
2. Start the local server:
   ```bash
   python3 -m http.server 8000
   ```
3. Open `http://localhost:8000` in your browser.

## Push to GitHub Pages (Free)
1. Create a **public** GitHub repository and push all files in this folder (including `.github/workflows/update-data.yml`, `ratings.json`, and `schedules.json`).
2. Go to **Settings → Pages → Source: Deploy from a branch (`main` / root)**.
3. Go to **Actions → Daily Hoops Data Update → Run workflow** to verify the automated updater. It will run every morning at 10:00 AM UTC and stay active year-round.
