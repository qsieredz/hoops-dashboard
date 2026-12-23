# NCAA Basketball Resume & Matchday Dashboard (NC State & Charlotte)

100% live, zero-hardcoded-data college basketball dashboard built to test locally first and deploy seamlessly to **GitHub Pages**.

## Live Data Architecture
- **NET, KenPom (`KP`), BartTorvik (`TVK`), SOS:** 
- **Full-Season Schedules & Opponent Watchlist:** 
- **Live Game Scores, Standings, AP Top 25 & Box Scores:** P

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
