# MLB Forecaster

Forecasts for every MLB game: each team's chance of winning, the predicted runs, the run line
and the total, with the reasons behind each number. A Python pipeline runs in GitHub Actions and
writes JSON; a static React site on GitHub Pages shows it. Live scores, live box scores and news
load straight from ESPN in the visitor's browser, so there is no server to keep awake.

Built like [NBA Forecaster](https://keepas3.github.io/NBA-Predictor/) and
[NFL Forecaster](https://keepas3.github.io/NFL-Predictor/), and meant to join them on the
[hub page](https://keepas3.github.io/).

**Status: draft.** It runs locally with real ESPN data; it is not deployed yet (see
[Deploying](#deploying)).

## What's on the site

- **Home.**
  - **News:** the latest MLB headlines from ESPN.
  - **Games:** by day (with tabs for the next few game days), or in a 7-day or month calendar,
    with starting pitchers, forecasts, live scores and results. In the off-season it says when
    spring training and Opening Day start.
  - **Standings:** the six divisions and each league's wild-card race (with the cut line), for
    this season or a past one, with run differential, home and road records, last ten, streaks,
    clinch marks and each team's next game or postseason finish.
- **Game pages.**
  - **Forecast:** the win chance, predicted runs, run line (with the chance to cover) and total,
    and the steps that build them: team ratings, park, home field, starting pitchers, each with
    the runs it adds to the margin and to the total.
  - **Starting pitchers:** both starters, how the model rates each against an average starter
    and against his team's usual rotation, and how many innings it expects from him.
  - **Injury report:** both teams' listed players, starting pitchers first.
  - **Comparison:** once the forecast is locked, ESPN's projection and the betting market.
  - **Once a game starts:** the bases, count and outs; the line score with runs, hits and errors;
    the winning, losing and saving pitchers; every scoring play; the win chance through the
    game by half-inning; team stats side by side; and both lineups and pitching staffs.
  - **Games before the site went live** show what the model said in the backtest, next to the
    closing betting line.
- **Team pages.** Record and ratings, the home park's run factor, the rating through the season,
  the starting pitchers with the model's view of each, the schedule, the injury report, results,
  player stats (batting and pitching) and the roster by position group (every column sorts).
- **Ratings.** Every team's net, offense and defense rating, record and park factor, with an
  AL/NL filter.
- **Players.** Batting and pitching leaders for this or a past season, regular season or
  postseason, with MLB's own qualifying minimums (3.1 plate appearances or one inning per team
  game), filters by league, team and starter/reliever, and a page per player with his game log
  and season-by-season lines.
- **Track record.** How the locked forecasts have done (accuracy, Brier score, log loss,
  calibration), next to ESPN's projection and the betting market on the same games.
- **How it works.** The method in plain words, with the backtest results.

## What goes into a forecast

1. **Team ratings.** Each team gets an offense and a defense rating in runs per game, fitted by
   weighted ridge regression to every game on file:

   `home runs = (league average + half of home field + home offense − away defense) × park`

   Only the nine regulation innings count (extra innings start with a runner on second), each
   side weighted by the innings it batted. Recent games weigh most, older seasons are discounted
   again at each new season, and ratings are pulled toward average.
2. **Parks.** A multiplicative run factor per venue, fitted from what was scored there against
   what the teams' ratings predicted, with a long memory and shrunk toward average.
3. **Home field.** One league-wide term, switched off at neutral sites (the Tokyo, Seoul,
   London and Mexico City series).
4. **Starting pitchers.** The baseball counterpart of the NFL model's quarterback layer. Each
   starter gets two decayed, shrunk ratings from his starts: one from strikeouts, walks and home
   runs (a FIP-style number) and one from runs allowed. The forecast adds
   `(k_fip·FIP rating + k_ra·runs rating − team rotation) × expected innings / 9` to what his
   team allows. The weights `k_fip` and `k_ra` are fitted on the tuning seasons. With no probable
   starter listed, the team's usual rotation stands in.
5. **Win chance.** `Phi(margin / sigma)`, with sigma measured from past games. The run line
   chance (`P(win by 2+)`) uses the same curve.

Not in the model yet: lineups and injuries to hitters, bullpen fatigue, weather, platoon splits,
rest and travel. The latest full season is held out to judge the model honestly
(`scripts/backtest.py`).

### Baseball specifics

- **Many games a day.** Each game has its own lock windows; the pipeline runs every ten minutes
  through game hours.
- **Doubleheaders.** Game 2 often has no real start time ("after game 1"). It is never
  final-locked from a placeholder time; its final lock waits until game 1 is over.
- **Postponed, suspended and cancelled games** are never graded, even if locked. A makeup is a
  new ESPN event with its own forecast.
- **Seven-inning games** (2020–21 doubleheaders) and rain-shortened games count with the innings
  played; the ratings weight runs by innings batted.
- **Spring training** is locked as a rehearsal (`rehearsal.jsonl`) and never counted.

## Locks: which forecast gets graded

| Badge | Meaning |
|---|---|
| *(none)* | More than 24 hours before first pitch: nothing locked yet. |
| **Early lock** | Saved on the first run within 24 hours of first pitch. Graded only if the final lock is missed. |
| **Locked** | The final lock, 60 to 5 minutes before first pitch, once the starters are confirmed. This is the one that's graded. |

Each lock holds the forecast, its breakdown, the starting pitchers it assumed, ESPN's projection,
the betting line and both injury reports. If a different pitcher starts, the game is still
graded and the Track record counts those games openly.

## How it runs

```
cron-job.org pinger (every 10 min, 13:00-07:00 UTC) --> GitHub Actions: tick.yml (one idempotent job)
  ESPN --> new results + box scores --> refit --> probable starters, injuries --> forecasts --> locks --> site JSON
  state (CSV/JSONL) committed to the `data` branch; main never gets bot commits
  Vite build + GitHub Pages deploy, only when the site data changed
Browser: static site reads data/*.json; asks ESPN itself for live scores, live box scores and news
```

- **State** lives on the orphan `data` branch as text files: `games.csv`,
  `pitching/{season}.csv` and `batting/{season}.csv` (one line per player per game),
  `predictions.jsonl` (append-only), `rehearsal.jsonl`, `snapshots.jsonl`, `state.json` and past
  `standings/`. Commit times there prove when each forecast was made.
- **Due check.** `scripts/due_check.py` uses only the standard library and decides in seconds
  whether a ping has anything to do: a lock due, a result expected (three hours after first
  pitch), game 1 of a doubleheader far enough along, or the last full run over three hours old.
- **Pushes to `main`** also run the workflow, so site changes go live right away.
- **Backstop.** An hourly GitHub cron keeps things going if the pinger stops, but it often runs
  late and can miss the final-lock window.

## Local setup

Needs [uv](https://docs.astral.sh/uv/) and Node 24.

```powershell
uv sync
git worktree add state data          # the data branch, where the pipeline keeps its state
cd web; npm install; cd ..
```

Day-to-day commands:

```powershell
uv run python -m mlb_predictor.tick                    # one pipeline run: sync, refit, forecasts, locks, export
npm --prefix web run dev -- --port 5177 --strictPort   # the site on http://localhost:5177, reading web/public/data
uv run pytest                                          # Python tests
npm --prefix web test                                  # site tests
```

Run the pipeline once before starting the site, so `web/public/data` has something to show.
Running it locally writes to `state/`, but nothing is pushed. Set `MLB_STATE_DIR` to point a
run at a scratch copy of the state.

Model work:

```powershell
uv run python scripts/backfill.py 2025 2024 2023 2022   # history (about 25 min a season at 90 requests a minute; cached in cache/)
uv run python scripts/backfill.py --benchmarks 2026     # ESPN projection and betting odds for the holdout season
uv run python scripts/reparse_box.py                    # rebuild the player lines from cached box scores (no network)
uv run python scripts/tune.py --write                   # rating decay, season carry, ridge, park and pitcher settings
uv run python scripts/backtest.py --write-params        # starter weights, sigma and the total offset, judged on the holdout
```

`config/params.json` holds the tuned values and `config/backtest_summary.json` the headline
results shown on the "How it works" page. Both are committed, so changes are reviewed like code.
ESPN requests are limited to 90 a minute (`ESPN_MAX_REQUESTS_PER_MINUTE`, hard cap 150).

## Deploying

This repository deploys itself: every run of the **Tick** workflow that changes the site data
rebuilds the site and publishes it to GitHub Pages. To set it up:

1. Use a **public** GitHub repository (`Keepas3/MLB-Predictor`, to match the hub's links).
   Runner minutes are free there, and ten-minute pings would use up a private repo's allowance.
2. Push `main` and the `data` branch:
   ```powershell
   git remote add origin https://github.com/<you>/<repo>.git
   git push -u origin main
   git -C state push -u origin data
   ```
3. Turn on Pages: *Settings → Pages → Build and deployment → Source: GitHub Actions*.
4. Run the **Tick** workflow once by hand (*Actions → Tick → Run workflow*, tick "force").
   The site appears at `https://<you>.github.io/<repo>/`.

### Turning on the pinger

The final lock needs a run inside the window 60 to 5 minutes before each first pitch, which
GitHub's own cron can't promise. An outside service starts the workflow instead.

1. Create a fine-grained personal access token. Limit it to this one repository with
   **Actions: Read and write**, and nothing else.
2. On [cron-job.org](https://cron-job.org) add a job:
   - **URL:** `https://api.github.com/repos/<you>/<repo>/actions/workflows/tick.yml/dispatches`
   - **Method:** POST
   - **Body:** `{"ref":"main"}`
   - **Headers:** `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`,
     `Content-Type: application/json`
   - **Schedule:** every 10 minutes, 13:00 to 07:00 UTC. That covers every first pitch, from
     early-afternoon Eastern games to late West Coast games and extra innings.
3. Most pings finish in seconds ("nothing due").

### The hub and the sport menu

The button at the top right (`MLB ▾`, `web/src/components/SportMenu.tsx`) opens **Home** (labelled
"My Hub", the hub page) and a **Sports** group with NBA, NFL and MLB. This sport carries a tick
and links back to this site's own home page. The sports come from `web/src/sports.ts`; the hub
page (`hub.js` in `keepas3.github.io`) and the NBA and NFL sites list MLB too. To add another
sport, add it to all of those lists.

## Backtest

<!-- BACKTEST -->
Settings tuned on 2023–2025 (2022 warms the ratings up), then judged once on the **2026 season held
out** (2,469 regular-season and postseason games; `scripts/backtest.py`, 2026-12-08). Every game is
predicted only from games before its date.

| | Winners | Brier | Log loss | Margin error | Total error |
|---|---|---|---|---|---|
| **Model** | 56.9% | 0.2440 | 0.6808 | 3.46 runs | 3.52 runs |
| Model without starting pitchers | 55.9% | 0.2448 | 0.6826 | 3.47 | 3.54 |
| Betting market (closing line) | 57.2% | 0.2431 | 0.6791 | | 3.45 |
| ESPN projection | 55.7% | 0.2456 | 0.6844 | | |
| Team with the better record | 54.5% | | | | |
| Always the home team | 52.9% | 0.2492 | 0.6915 | | |

Log-loss differences per game, with 95% bootstrap intervals:

- **Model vs always home:** −0.0107 [−0.0161, −0.0053]. Clearly better.
- **Model vs ESPN's projection:** −0.0036 [−0.0082, +0.0009]. Better, but not certainly.
- **Model vs betting market:** +0.0018 [−0.0009, +0.0045]. Slightly worse, within noise. The
  closing line already knows the confirmed lineups and weather.
- **Starting pitchers vs without:** −0.0018 [−0.0043, +0.0007]. The layer helps, though one season
  alone can't prove it.

Fitted starter weights: 0.86 on the strikeout-walk-homer rating (95% range 0.58 to 1.15) and 0.22 on
the runs-allowed rating (−0.19 to 0.62). Sigma 4.25 runs; totals get +0.11 runs. Calibration: games
called 50–60% were won 55.4% of the time (predicted 54.4%); 60–70% were won 61.9% (predicted 63.1%).

Caveat: the backtest gives the model the pitcher who actually started. Live forecasts use the
announced probable starter, usually but not always the same.

Tuned settings: a team game's weight halves in about 350 days and 70% of a team's rating carries
into the next season; ridge 40; park factors halve in about 2.7 years and are shrunk by 120
park-games (chosen on runs error, since parks move the total more than the winner); pitcher values
halve in about 700 days. The surface is flat: the five best rating settings differ by less
than 0.0001 log loss. See `config/params.json`, and `reports/tune.log` after a run.

## Data sources

- **ESPN's public API** (no key) supplies scores, box scores, probable pitchers, injury reports,
  rosters, standings, ESPN's projection, the betting line and the news feed. Team logos and
  headshots come from ESPN's image server.
- **Highlights and "More on Google"** are plain search links to YouTube and Google. Nothing is
  embedded, and the site sends them no data beyond the search itself.

## Honest limits

- Single baseball games are close to coin flips: even good models pick about 57–59% of winners.
  The probabilities matter more than the picks, which is why the Track record leads with the
  Brier score and calibration.
- The model knows the starting pitchers but not the lineups: a star hitter resting today is not
  in the number.
- The betting market usually beats a public model like this one. The Track record compares them
  on the same games.
- ESPN's API is undocumented and could change. Parsers are tolerant, tests run against recorded
  responses, and the site falls back to the last exported scores if live polling fails.
- This is a statistics project, not betting advice. It is not affiliated with Major League
  Baseball or ESPN.
