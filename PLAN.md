# MLB Forecaster: plan (draft for review)

Written 2026-12-07, before any building starts. Nothing here is built yet, and nothing is committed.
This is a third forecaster beside [NBA Forecaster](https://keepas3.github.io/NBA-Predictor/) and
[NFL Forecaster](https://keepas3.github.io/NFL-Predictor/), joined by the hub at
https://keepas3.github.io/. It uses the same architecture: a Python pipeline in GitHub Actions,
state on an orphan `data` branch, locked forecasts graded on a Track record page, and a static
React/Vite site on GitHub Pages.

The facts about ESPN's API below come from probes run on 2026-12-07 (in the off-season), with
throwaway scripts kept outside the repo. A few things can only be seen during games. Those are
marked **verify in spring**, and spring training (from 2027-02-19) is when they get checked.

---

## Summary of decisions

| # | Topic | Decision |
|---|---|---|
| 1 | Data | ESPN's keyless site API for schedule, probable starters, box scores, injuries, rosters, standings and news, plus ESPN's core API for ESPN's own win projection and multi-book odds. Backfill 2015–2026 day by day. |
| 2 | Model | Runs-based team ratings (offense, run prevention) with home field **and park terms** in the base. A **starting-pitcher layer from day one**: the starter's shrunk value minus the team's usual rotation, times the starter's expected share of innings. Bullpen comes later, as a backtest candidate. |
| 3 | Backtest | Warm-up 2015–2021, tuning 2022–2025, **holdout 2026**. Baselines: always-home, better record, the betting market (no-vig moneyline), and ESPN's projection. |
| 4 | Locks | Early lock at the first run within 24 h of first pitch. Final lock **60 to 5 min** before first pitch. Postponed games are void. Result due 3 h after first pitch. |
| 5 | Site | Days, not weeks. Starting pitchers on every card and game page. A baseball box score (line score by inning, batting and pitching tables). Standings by division plus a wild-card view per league. A new Starters page. |
| 6 | Shared code | **Copy again for now**, from NFL, into a clearly marked `core/` boundary with a drift check. Extract a shared package later, adopted one repo at a time in each sport's off-season. |
| 7 | Hub and switcher | At go-live: set MLB's `url` in `hub.js`, and add MLB to `web/src/sports.ts` in all three sites (steps in section 7). |

## Your answers (2026-12-07)

- **Q1:** copy then extract. MLB copies NFL's near-identical files into a `core/` boundary; a
  shared package comes later, one repo per off-season.
- **Q2 and Q3:** launch now. The site goes live as soon as M1–M4 are built (December), showing
  the 2026 archive, standings, ratings and the backtest. Locks and forecasts fill in on the live
  site as games arrive: the spring-training rehearsal from Feb 19, graded forecasts from Opening
  Day (Mar 24). The milestone months below are superseded: they run back to back now.
- **Q4:** backfill at the default 90 requests a minute (about 6 hours).

## Open questions (answered above)

These were the questions, kept for the record.

- **Q1. Shared code (section 6).** Copy now into a `core/` boundary and extract later
  (recommended), or extract a shared package first? This reverses the earlier "extract when
  starting MLB" recommendation. Section 6 explains why.
- **Q2. Spring-training rehearsal (section 4).** Push the repo around 2027-02-15 so the real
  workflow and pinger can rehearse locks on exhibition games? The site would be public but
  labeled "preseason test". Recommended: yes. The other choice is to go live on Opening Day
  without a rehearsal.
- **Q3. Scope on Opening Day (milestones).** Launch the full site on 2027-03-24/25, or launch the
  core (forecasts, game pages, standings, Track record) and add the Starters page and wild-card
  view in April? Recommended: launch the core and add those two pages after.
- **Q4. Backfill pace (section 1).** About 31,000 ESPN requests. At the default courtesy limit
  (90 a minute) that takes about 6 hours overnight. At the 150 hard cap it takes about 3½
  hours. Recommended: the default, overnight.

---

## 0. Repo and setup

- **Folder:** `C:\Projects\mlb-predictor` (this file is the only thing in it now).
- **GitHub:** `Keepas3/MLB-Predictor`, public (runner minutes are free on public repos, and
  ten-minute pings need that). Site: `https://keepas3.github.io/MLB-Predictor/`.
- **Starting point:** a copy of `nfl-predictor` *after* the NFL session lands its work, so MLB
  starts from the settled code. NFL is the newest copy and has the simplest model (no player
  layer). Two pieces come from `nba-predictor` instead:
  - The player-availability pattern in `model/players.py`, which the pitcher layer reuses.
  - The day-based home page, because MLB plays every day.
- **Names:** package `mlb_predictor`, env vars `MLB_STATE_DIR`, `MLB_CACHE_DIR`,
  `MLB_SITE_DATA_DIR`, run with `uv run python -m mlb_predictor.tick`.
- **Python** ≥ 3.14 with uv; numpy, pandas, requests, tzdata (same as NFL). **Node 24** for the site.
- **Dev ports:** site on **5177** (`--strictPort`). It avoids 5173 (NBA), 5174 (NFL), 5176 (hub
  server) and 8501, and also 5175, which Vite picks on its own when 5173/5174 are busy.
  `.claude/launch.json` gets a `web` entry on 5177 and, like NFL's, a `hub` entry on 5176.
- **Config, hand-written and committed:**
  - `config/teams.json`: 30 teams with ESPN id, abbreviation, league (AL/NL), division and home
    venue id.
  - `config/venues.json`: ESPN venue id → name, lat/lon, time zone, roof (open, dome, retractable).
    It covers temporary homes (Athletics in Sacramento, the Rays' 2025 season at Steinbrenner
    Field) and neutral sites (Tokyo Dome, London, Mexico City, Seoul, Rickwood Field,
    Williamsport).
  - `config/params.json`: tuned values.
  - `config/backtest_summary.json`: headline backtest results.
- **State on the `data` branch:**
  - `games.csv` (one row per ESPN event, postponed ones included and flagged)
  - `pitching/{season}.csv` (every pitcher line)
  - `batting/{season}.csv`, **from 2022 only**, kept for a later lineup layer. Older batting adds
    about 4 MB a season to every checkout for no current use.
  - `predictions.jsonl`, `snapshots.jsonl`, `state.json`, `standings/`
- **Size check:** pitching is about 22,000 rows (~1.5 MB) a season and batting about 63,000 rows
  (~4 MB). With `games.csv` (~6 MB), pitching for 12 seasons and batting from 2022, the data
  branch stays around 45 MB, small enough for the shallow checkout each tick does.

## 1. Data: what ESPN really gives

Site API: `https://site.api.espn.com/apis/site/v2/sports/baseball/mlb/`
Core API: `https://sports.core.api.espn.com/v2/sports/baseball/leagues/mlb/`
Both are keyless. The site API sends `Access-Control-Allow-Origin: *`, so the browser can poll
live scores directly, as the NBA and NFL sites do.

### Scoreboard: `/scoreboard?dates=YYYYMMDD`
- **One ET day per call.** Date ranges (`dates=20250601-20250630`) return HTTP 400.
  `dates=2025` returns at most 1,000 events (17 MB) and ignores `seasontype`, so spring training
  is mixed in. **Backfill goes day by day**, using `leagues[0].calendar`, which lists game days
  (`calendarType: "day"`).
- **Season type** is on `event.season.type`: 1 = spring training (competition type `EXH`),
  2 = regular season (`STD`), 3 = postseason. **Decision:** spring training is never modeled or
  shown. It is used only for the lock rehearsal (Q2).
- **Probable starters:** `competitors[].probables[0]` (`probableStartingPitcher`) gives the
  athlete id, name, W-L and ERA.
  - Finished games still carry it, back to 2002. In all 24 sampled games from 2024–2026 it
    matched the box score's starting pitcher.
  - Games scheduled for 2027 have none yet.
  - **When probables appear is verify in spring.** MLB clubs usually name starters one to five
    days ahead. ESPN shows them once MLB lists them, and "TBD" games simply have no entry.
  - Throws (L/R) is not on the probable; it comes from `/teams/{id}/roster` (`throws`, `bats`).
- **Start times:** games whose time isn't set yet have `timeValid: false` and a placeholder time
  of 04:00Z or 05:00Z (midnight ET). All 2027 games look like this today.
  **Rule:** no lock and no due-check timing on a game with `timeValid: false`.
- **Line score:** `linescores` per inning, plus `hits` and `errors` per team. A home team that
  doesn't bat in the 9th has 8 entries.
- **Odds:** none on scoreboard events, past or future (in every sample).
- **Doubleheaders:** two separate events with their own ids. `notes[].headline` reads
  "Doubleheader - Game 1" or "Doubleheader - Game 2 - Makeup from April 5" (ALL CAPS in 2020).
  Game 2's listed time is only an estimate when it follows game 1.
- **Postponed games:** the original event stays as `STATUS_POSTPONED` (spring games also show
  `STATUS_CANCELED`), with a note such as "Rain - Makeup date April 6". **The makeup is a new
  event id.** From Feb 20 to May 5, 2025 there were 12 postponed and 12 canceled events.
- **Suspended games:** `competition.wasSuspended` is the flag. None turned up in the samples.
  Whether a resumed game keeps its id and original date is **verify in season**. The plan
  assumes it keeps its id and is graded when it goes final.
- **Seven-inning doubleheaders (2020–21):** the status detail says `Final/7`, but
  `format.regulation.periods` still says 9. So the parser marks them from season + doubleheader
  note + innings played.
- **Neutral and international sites:** `neutralSite: true` was set for the 2025 Tokyo Series and
  the 2025 Las Vegas spring games. `venue.address` has no country field, so `venues.json`
  carries the location.
- **Quirk:** the Athletics are id 11, `ATH`, named just "Athletics" (event names read
  "Athletics Athletics").
- **2027 schedule (ESPN, today):**
  - Spring training: Feb 19 to Mar 23.
  - Opening Night: BOS @ SEA on Mar 24.
  - Full slate: Mar 25.

### Summary: `/summary?event=ID` (~1 MB raw)
- **Box score, back to at least 2005.** `boxscore.players[team].statistics` has two groups:
  - **batting:** H-AB, AB, R, H, RBI, HR, BB, K, #P, AVG, OBP, SLG, with `position`, `starter`
    and `batOrder`. Substitutes share their slot's `batOrder`.
  - **pitching:** IP, H, R, ER, BB, K, HR, PC-ST, ERA, PC, with `starter: true` on the starting
    pitcher.
  - Unlike NFL, **positions are in the box score**. There is no HBP or batters faced per pitcher.
  - `boxscore.teams` adds batting, pitching and fielding team totals.
- **Odds in `pickcenter`:**

  | Seasons | What's there |
  |---|---|
  | 2015–2023 | Consensus, numberfire and teamrankings moneylines and totals (one number, no open/close) |
  | 2024, 2025 | Empty |
  | 2026 | DraftKings: moneyline **open and close**, total, run line |

- **No `predictor`** in finished-game summaries. Whether pre-game summaries have it is **verify in
  spring**. If not, the core API has it (below).
- `winprobability` (about 70 in-game points), `plays`, `atBats` and `playsMap` are most of the
  megabyte. The pipeline slims them before caching. The site reads them live from ESPN.
- It also has `injuries`, `rosters`, `seasonseries`, `gameInfo` (venue id, attendance, duration)
  and `header.competitions[0].competitors[].probables`.

### Core API
- **ESPN's win projection:** `events/{id}/competitions/{id}/predictor`.
  - It gives `gameProjection` (win %) and per team `starterAdjustment`, `bullpenAdjustment`,
    `battingAdjustment` and `parkAdjustment`.
  - Present in 2021–2026 samples. For 2019, ESPN answers "Predictor is not supported".
  - `lastModified` is about 11:05 UTC on game day, so it is a morning projection.
  - It plays the role of NBA's BPI and NFL's FPI on the Track record.
- **Odds:** `events/{id}/competitions/{id}/odds`.

  | Season | Books |
  |---|---|
  | 2019 | 10 |
  | 2021–2022 | 14–15 |
  | 2023 | Several, with closing lines |
  | 2024 | 12 (includes "Live Odds" feeds) |
  | 2025 | ESPN BET |
  | 2026 | DraftKings |

  There is junk in it (a 2019 "Caesars Sportsbook" line of TB −6000). **Rule:** drop live feeds,
  remove the vig, and take the median across books.

### Other endpoints
- **`/injuries`** (league-wide): 148 entries in December, all "Out" or "Suspension", with
  `details` (body part, detail, side, expected return date). In-season statuses (Day-To-Day,
  10/15/60-Day IL) are **verify in spring**. The athlete id comes from links/uid, as in NFL.
- **`/teams/{id}/roster`:** grouped Pitchers, Catchers, Infielders, Outfielders, Designated
  Hitter, with bats/throws, status and injuries.
- **`/news`:** same shape as NFL's.
- **`/teams`:** the 30 teams.
- **Standings** (`apis/v2/sports/baseball/mlb/standings?level=3`):
  - Structure: AL/NL, each with East, Central and West. Past seasons work (`&season=2015`).
  - Entries carry wins, losses, `winPercent`, `gamesBehind` (**division** GB), `playoffSeed`,
    `clincher`, magic numbers, home/road, last ten, streak, runs for/against and
    `OTWins/OTLosses` (extra innings).
  - **No wild-card games-behind**, so the export computes it.
  - Teams can finish at 161 games (an unplayed makeup).

### Backfill cost
- **Requests:** 12 seasons (2015–2026), about 250 scoreboard days each (spring days are fetched
  and dropped), plus a summary for every regular-season and postseason game. That is about
  3,000 scoreboard calls and 28,000 summaries.
- **Time:** about 6 h at the 90/min default, about 3½ h at the 150/min cap (Q4). It resumes from
  the cache if stopped.
- **Benchmarks:** the holdout season also needs ESPN's projection and core-API odds, about
  5,000 more calls (~1 h). The 2026 DraftKings line comes free with the summaries.
- **Why 2015:** ESPN goes back further (scores to 2002, box scores to at least 2005), but older
  seasons add little. Ratings and pitcher values need about two seasons of warm-up, which
  2015–2016 provides.

## 2. Model

### Layers, in order

| Order | Layer | When |
|---|---|---|
| 1 | Team ratings (offense, run prevention) + home field + **park terms** | Base, M2 |
| 2 | **Starting pitcher** | Day one, M2 |
| 3 | Bullpen: quality split from the starter, and fatigue | M2 candidate, kept only if the backtest says so |
| 4 | Lineups (rested regulars), platoon vs L/R starters, travel and rest, weather | Later, not in v1 |

### 2a. Team ratings in runs
The same weighted ridge fit as NFL's `ratings.py`, kept as running normal equations, with runs
instead of points:

```
home runs/9 = league average + park[venue] + home/2 + home offense − away run prevention
away runs/9 = league average + park[venue] − home/2 + away offense − home run prevention
```

- **Nine-inning runs with exposure.** The fit uses runs from innings 1–9 of the line score, and
  scales each side by innings batted: 8 when the home team doesn't bat in the 9th, 7 in the
  2020–21 doubleheaders, fewer in rain-shortened games. The weight is innings/9.
  Extra innings (with the automatic runner since 2020) are left out of the fit, so they don't
  inflate ratings. The win/loss always uses the final score.
- **Park terms**, one per ESPN venue id (not per team, so temporary homes get their own):
  - They are in the base because Coors Field and similar parks otherwise leak into Colorado's
    offense and pitching ratings and wreck predicted totals.
  - They cost about 40 more columns in the same fit, with a heavy ridge and a much longer memory
    than team ratings (half-life about 3 years). That way a wall move (Baltimore 2022) shows up
    slowly.
  - Neutral and one-off sites get park 0.
- **Home field** is one league-wide term, set to 0 at neutral sites (as NFL does). The listed home
  team still bats last, which may leave a small edge. The few neutral games don't justify a
  term for it.
- **Starting guesses, then tuned:** team half-life about 120 days, season carry about 0.5, and a
  ridge in games.
- **Run environment:** the league average follows the decay, so the 2023 rule changes (pitch
  clock, shift ban) and the 2022 universal DH are absorbed rather than modeled.

### 2b. Starting pitcher (day one)
This reuses NBA's availability pattern (`players.py`): team ratings describe the starters a team
has actually used, so only **tonight's starter's difference from that** is added.

```
starter adjustment (runs the team allows) = k × (v_tonight − v_rotation) × expected IP / 9
```

- **`v` (pitcher value, runs per 9 vs league average).** It is built from every pitching line in
  the box scores, in two flavours that become two backtest features (as NBA's `k_box` and
  `k_onoff`):
  - **Fielding-independent:** `(13·HR + 3·BB − 2·K) / IP`, put on the run scale against the
    league for that season. It is the most stable signal.
  - **Runs allowed per 9:** opponent- and park-adjusted, by subtracting what the opponent's
    offense rating and the park predicted at the time. It is noisier but carries more.
  - Starts count fully. Relief innings count at a reduced weight, minus the league's
    reliever-vs-starter gap (relievers' rates look better in short stints). Both are tuned.
- **Decay:** a long memory, about a one-year half-life (tuned), carried across seasons.
- **Shrinkage:** each flavour is pulled toward a prior with pseudo-innings, about 70 IP for the
  fielding-independent one and about 250 IP for runs allowed (both tuned). A pitcher with a
  short record sits close to the prior.
- **Prior for newcomers:** the prior is the league-average starter, plus a newcomer penalty
  (tuned, about +0.4 runs/9 to start) for pitchers with no MLB innings. Call-ups are below
  average on the whole.
- **`v_rotation`:** the innings-weighted average `v` of the team's starters across the rating
  window, decayed the same way as the team ratings. A pitcher out for months has almost no
  weight in it, so nothing is counted twice. When he returns, the team gets him back.
- **Expected innings:** a moving average of his recent innings per start, shrunk toward the
  league average (about 5.2 IP since 2022).
  - **Openers** (recent starts under about 2.5 IP) get a short share automatically, and the rest
    of the game is the team's usual staff.
  - Bulk pitchers who follow an opener are not modeled in v1.
- **`k`** is fitted in the backtest. It should land near 1 if `v` is on the right scale.
- **No probable listed (TBD):** adjustment 0 (the team's usual rotation). The forecast says so.
- **On the site:** "Starter: Skenes, −1.4 runs/9 vs average; Pirates' usual rotation −0.3 →
  Pirates allow 0.6 fewer runs."

### 2c. A starter change late in the day
- The forecast always uses ESPN's current probable, refreshed every run.
- **Changed between the early and final lock:** the final lock uses the new starter, and the lock
  record notes the change.
- **Changed after the final lock** (scratched in warm-ups): the final lock stands and is graded as
  is. Grading compares the locked probable with the box score's starter and flags "starter
  changed after lock". The Track record counts these openly.
  - This is the same honesty rule as missed final locks: no cherry-picking.
  - A locked starter who follows an opener and pitches 3 or more innings is *not* a change.
- Nothing is ever locked after first pitch (unchanged rule).

### 2d. Bullpen (M2 candidate)
Run prevention already includes the bullpen. Two features are tried, and each is kept only if it
helps on the tuning seasons, the way NBA's schedule features were treated:
1. **Split quality.** Use the box score to divide run prevention into a starter part and a
   bullpen part, so a short expected start leans more on the bullpen.
2. **Fatigue.** Relief pitches the team threw in the last one to three days.

### 2e. From runs to a forecast
- **Shown:** predicted runs for each team, the total, and the run margin.
- **Win chance:** two links compete on the tuning seasons, and the lower log loss wins.
  - **(a)** `Phi(margin / sigma)` as in NBA/NFL, with sigma fitted (about 4.4 runs). It is the
    simplest reuse.
  - **(b)** A runs distribution per team (negative binomial, dispersion fitted):
    `P(win) = P(home > away) + P(tie after 9) × p_extras`, with `p_extras` about 0.52 for the
    home team.
  - If (b) wins, the game page can also show over/under and run-line (±1.5) chances.

## 3. Backtest

| Role | Seasons | Why |
|---|---|---|
| Warm-up (state only, not scored) | 2015–2021 | Pitcher values need about two seasons of history. 2020 (60 games, regional schedule) and 2021 (seven-inning doubleheaders, no universal DH) are odd, so they shape state but are not judged. |
| Tuning | 2022–2025 | Universal DH throughout, pitch clock from 2023: the game as it is now. About 9,800 games. |
| **Holdout** | **2026** | Looked at once, after tuning. About 2,470 games. Its DraftKings close comes free with the summaries, and ESPN's projection comes from the core API. |

**Variants:**
- base (team ratings + park + home)
- base + starter
- base + starter + bullpen, one candidate at a time
- the two win links

Paired bootstrap confidence intervals between variants, as in NBA's `backtest_summary.json`.

**Baselines:**
- **Always home.**
- **Better record:** the higher season-to-date win %. Before 10 games, last season's record.
  Ties go to the home team.
- **The market:** the no-vig moneyline. For 2026, DraftKings' **closing** line. For tuning
  seasons, whatever ESPN has (`pickcenter` consensus 2022–23, the core-API median 2024–25).
- **ESPN's projection** (`gameProjection`), 2026 in full and the tuning seasons where cheap.

**Metrics:** accuracy, Brier score, log loss, calibration, mean absolute error of runs (margin and
total).

**Expectations, stated up front.** Baseball is the noisiest of the three sports. Even heavy
favorites lose often, so everyone, the market included, will land somewhere in the mid-to-high
50s for accuracy, with log loss near 0.68. Success means:
- clearly beating always-home and better-record,
- base+starter beating base, with the interval clear of zero,
- an honest, small gap to the market.

**Gate to M3:** if the starter layer doesn't beat base on the tuning seasons, stop and rework it
before going live. The starter is the point of an MLB model.

## 4. Locks and timing

| Badge | Meaning |
|---|---|
| *(none)* | More than 24 h before first pitch, or the start time isn't set yet (`timeValid: false`). |
| **Early lock** | Saved on the first run within 24 h of first pitch. Graded only if the final lock is missed. |
| **Locked** | The final lock, **60 to 5 minutes** before first pitch, when starters are confirmed and lineups are usually out. This is the one that's graded. |
| **Void** | The game was postponed or canceled. Not graded. The makeup is a new event with its own locks. |

**Why 60–5 minutes:**
- Lineups are usually posted a few hours before first pitch (exact timing is **verify in spring**),
  and v1 doesn't use lineups anyway.
- Late starter scratches are rare and can't be caught in time in any case.
- So the window only needs to be wide enough to be reliable. NBA's 40 minutes gives 3–4 pings;
  60 gives about 6. That matters when 10–15 games start at 19:05–19:10 ET and GitHub dispatch
  sometimes lags.

**`scripts/due_check.py` (stdlib only, as in NBA/NFL):**
- `EARLY_HOURS = 24`
- `FINAL_CHECK_MINUTES = 65` (kept at or above the 60-minute window start; a test checks this)
- `RESULT_AFTER_MINUTES = 180`. Nine innings take about 2 h 40 min with the pitch clock, so a
  result is due at 3 h and on every ping after until it's stored.
- **New in MLB:** `RESULT_BACKOFF_HOURS = 6`. After 6 h (long rain delay, suspended game), only
  the periodic refresh looks again, so one stuck game can't trigger a full run every ten minutes.
- `REFRESH_HOURS = 3` (probables, start times, postponements, injuries).
- Games with `timeValid: false` are skipped. Postponed and canceled games leave `upcoming`.
- **Doubleheader game 2** (start time follows game 1): the listed time is only an estimate.
  - From game 1's first pitch + 2 h 15 min, game 2 is due on every ping until it has a final
    lock. Each run asks ESPN and locks once game 2 is within 60 minutes or game 1 is final,
    still only while game 2 is `pre`.
  - If that fails, the early lock stands, as with any missed window.

**Pinger (cron-job.org):**
- Every 10 minutes, **13:00–07:00 UTC**, from late March to the end of the postseason (and from
  the spring rehearsal if Q2 is yes).
- That covers 11:35 a.m. ET school-day games (window opens 10:35 ET) through West Coast night
  games ending around 05:00–06:00 UTC.
- Pre-dawn international openers (e.g. Tokyo at about 06:00 ET) fall outside it. They get an
  early lock, plus the hourly backstop.
- Expect about 25–35 full runs a day, each a minute or two. Most pings stop at "nothing due".

**At each lock:** the snapshot holds:
- the forecast and its breakdown
- both probables (id, name, value, expected IP)
- ESPN's projection (core `predictor`)
- the market (core `odds`, or `pickcenter` if the pre-game summary has it, **verify in spring**)
- both injury lists

**Rehearsal (Q2):** in spring training, the full machinery runs on exhibition games. Locks go to a
separate `rehearsal.jsonl` that is never graded or shown. The rehearsal checks:
- ping timing and the share of finals inside the window
- when probables appear
- what pre-game summaries contain

## 5. Site: what differs from NFL

The NFL site is the base, with NBA's day-based home page. Hub contract, unchanged:
- `data/days/{YYYY-MM-DD}.json` with `games[]` (`id`, `tip`, `state`, `postponed`, `home`,
  `away`, `home_pts`, `away_pts`, `forecast.p_home`)
- `data/meta.json` (`season_label`, `generated_at`)
- `data/seasons/index.json`
- routes `#/game/{id}`, `#/ratings`, `#/track-record`, `#/methodology`, `#/?season=`

`home_pts`/`away_pts` keep their names (they hold runs) so the hub works without changes.

| Area | NFL today | MLB |
|---|---|---|
| Games list | By NFL week | **By day:** date strip (yesterday, today, tomorrow) plus 7-day and month calendars (NBA's). Doubleheaders marked G1/G2. Postponed games greyed with the makeup note. |
| Game cards | Teams, forecast | Plus **both starting pitchers**: name, throws, W-L and ERA, or "TBD". A badge if the starter changed after the lock. |
| Game page: forecast | Ratings → home field | Ratings → park → home field → **starting pitchers** (each side's adjustment) → win chance. A **starter comparison** panel: season line, last 5 starts, model value, expected innings. |
| Game page: live/final | Quarter scores, drives, passing/rushing/... | **Line score by inning** (R/H/E). **Batting tables** in lineup order (position, AB R H RBI HR BB K AVG OBP SLG, subs indented). **Pitching tables** (IP H R ER BB K HR PC-ST ERA, with W/L/S). Scoring plays, ESPN win chance through the game. Live: inning, outs, count, runners on base. |
| Standings | 8 divisions, AFC/NFC | **6 divisions** with an AL/NL filter: W-L, pct, GB, home/road, last 10, streak, run differential, seeds and clinch marks. **Wild-card view per league:** non-division-winners ranked, cut line after the 3rd spot, wild-card GB computed. The top two division winners get byes. Postseason series ("MIL wins 4-1") on cards. Archive back to 2015. |
| Team pages | Roster by unit | Roster by **Pitchers / Catchers / Infielders / Outfielders / DH** with bats/throws, the **rotation** (recent starters with model values), injured list, schedule by month. |
| Ratings | Net/off/def | Offense, run prevention, net (runs per game vs average), park factor of the home park. |
| **Starters** (new) | none | Every starting pitcher's model value, expected IP, starts, and the season line, sortable and filterable by team and league. NBA's Players page is the template. |
| Track record | FPI and market | **ESPN projection and market**, plus counts of void (postponed) games and starters changed after the lock. No ties. |
| Season label | "2026" | "2027" (same single-year style; the season is one calendar year). |

## 6. Shared code: copy again, or extract first?

**What's actually shared.** Comparing `nba_predictor` with `nfl_predictor`:

- **Near-identical code** (only names and constants differ):

  | File | Changed lines (NBA → NFL) |
  |---|---|
  | `ingest/http_session.py` | 0 |
  | `eval/metrics.py` | 3 |
  | `scripts/due_check.py` | 12 |
  | `tracking/grade.py` | 16 |
  | `tracking/locks.py` | 18 |
  | `store.py` | 27 |
  | the cached GET and rate limiter in `ingest/espn.py` | small |

  On the web side, the same holds for `News`, `Calendar`, `GameCard`, `seasons`, `DayPage`,
  `TrackRecordPage`, `news.ts`, and most of `bits.tsx` and `format.ts`. That is about 700 lines
  of Python and about 1,400 lines of TypeScript.
- **Diverged code:** `parse.py`, the model, `export/site.py`, `live.py`, the backtest,
  `GamePage`, `HomePage`, `LiveStats`, `RosterTable` and `api.ts`, by 50–100% of their lines.
  MLB rewrites all of these anyway (baseball box score, pitchers, two leagues), so no package
  would share them.

**Option A: extract first.**
- **What it means:** a new repo `forecaster-core`, holding a Python package (a uv git dependency
  pinned to a tag) and a small npm package (git dependency). NBA and NFL then switch to it, and
  MLB is built on it.
- **Cost:** roughly 1–2 weeks of sessions before MLB starts, plus a release step for every
  shared-code change while MLB is being built (when that code changes most: doubleheaders,
  postponement voids, `timeValid`).
- **Risk:** NBA is mid-season (regular season until April, playoffs to June), and NFL is in its
  final weeks and playoffs. A slip in locks, the due check or grading **silently loses final
  locks, which can't be recovered**, or breaks a Pages deploy. To avoid that, NBA and NFL would
  have to wait for their off-seasons to adopt it, so they would keep their copies for months
  anyway.

**Option B: copy again, into a boundary (recommended).**
- **What it means:** MLB copies the near-identical files into `src/mlb_predictor/core/` and
  `web/src/core/`. Each stays byte-identical to its NFL source, apart from a sport-constants
  block read from config. A local `scripts/check_core.py` diffs the three repos' core files and
  lists any drift.
- **Cost:** a core fix (a new ESPN quirk, a lock bug) has to be copied into three repos. With
  the drift check, that is mechanical.
- **Risk to the live NBA site:** none. MLB never touches it.

**When to extract.** Revisit after MLB M4 (Opening Day 2027), once MLB's core has settled.
- If the core files stayed near-identical, extract `forecaster-core` then, and have each repo
  adopt it **in its own off-season**: NFL from March to August 2027, NBA from July to September
  2027, MLB from November 2027 to February 2028.
- No month has all three sports off, so adopting one repo at a time is the only way to avoid
  touching a live season. A versioned package allows exactly that.

## 7. Hub and sport switcher (steps for go-live, not now)

Do these only once the MLB site is deployed and serving `data/meta.json`. Each is a small edit,
pushed by you after review.

1. **Hub:** `C:\Projects\keepas3.github.io\hub.js`, in `SPORTS`, the `mlb` entry:
   - set `url: "https://keepas3.github.io/MLB-Predictor/"`, replacing `null // not live yet`
   - update the blurb, e.g. "Runs-based team ratings and park factors, with each game's starting
     pitchers in the forecast."
   - check the hub with `?mlb=http://localhost:5177/` against the local MLB site first.
2. **NBA switcher:** `C:\Projects\nba-predictor\web\src\sports.ts`, add
   `{ key: "mlb", label: "MLB", name: "MLB Forecaster", url: "https://keepas3.github.io/MLB-Predictor/" }`.
3. **NFL switcher:** the same line in `C:\Projects\nfl-predictor\web\src\sports.ts`.
4. **MLB's own `sports.ts`** (part of M4): `THIS_SPORT = "mlb"`, all three sports listed.
5. **READMEs:** the NBA and NFL READMEs name the sibling sites in their switcher sentence. Add MLB
   there, and add MLB to the hub README if it lists sports.
6. The hub's local-testing comment (`?nfl=http://localhost:5174/`) can mention `?mlb=…:5177/`.

---

## Milestones

### M1: Skeleton and data backfill (December–early January)
- **Scaffold:** copy `nfl-predictor` (after NFL lands), rename to `mlb_predictor`, set up the
  `core/` boundary and `scripts/check_core.py`, write `teams.json` and `venues.json`, set up
  `.claude/launch.json` on 5177.
- **`ingest/espn.py`:**
  - MLB base URLs plus a core-API base.
  - Endpoints: scoreboard (day), summary, injuries, roster, standings, news, core `predictor`
    and `odds`.
  - Slimmers: summaries drop plays, atBats, playsMap and winprobability; tag-versioned like NFL.
- **`ingest/parse.py`** turns responses into:
  - **games:** id, ET date, `tip_utc`, `time_valid`, season, season type, state, status,
    postponed/canceled/suspended flags, doubleheader game number, neutral, venue id, home/away
    ids, final runs, runs and innings batted through 9, hits, errors, probable ids.
  - **pitching lines** (starter flag, outs, H, R, ER, BB, K, HR, pitches).
  - **batting lines** (2022 on).
  - **pregame benchmarks:** the market, ESPN's projection.
- **`scripts/backfill.py`:** 2015–2026 day by day, resumable from the cache. It also fetches
  2026's core predictor and odds.
- **Tests** against recorded responses: a normal game, extra innings, a home team not batting in
  the 9th, doubleheader G1/G2, postponed + makeup, a 2020 seven-inning game, the Tokyo neutral
  game, an opener, TBD probables, `timeValid: false`.
- **Done when:**
  - Tests pass.
  - `games.csv` has about 2,430 regular-season games a season (898 in 2020) plus the postseason.
  - Every final game has exactly one starting pitcher per side.
  - Final runs equal the line-score sums.
  - Postponed events are flagged and kept out of the model's game list.

### M2: Model and backtest (January)
- **Code:**
  - `model/ratings.py`: runs, nine-inning exposure, park and home terms.
  - `model/pitchers.py`: values, shrinkage, rotation baseline, expected IP.
  - `model/predict.py`: both win links, predicted runs and total.
  - `model/engine.py`: the replay, as in NBA/NFL.
- **Scripts:** `scripts/tune.py` (team decay, season carry, ridge, park memory, pitcher
  half-life, pseudo-innings, newcomer penalty, relief weight, `k`) and `scripts/backtest.py`
  (variants, baselines, bootstrap intervals). They write `config/params.json` and
  `config/backtest_summary.json`.
- **Gate:** base + starter beats base on the tuning seasons (interval clear of zero), and beats
  always-home and better-record on the 2026 holdout. The gaps to the market and to ESPN are
  reported honestly whatever they are.

### M3: Live forecasts and locks (February, rehearsed in spring training)
- **Pipeline:**
  - `tick.py`: sync recent days and the next 3, refit, injury list, probables (with throws from
    rosters), forecasts, due locks, grading, export.
  - `tracking/locks.py`: the 60–5 window, `timeValid` guard, doubleheader game 2, starter
    recorded.
  - `tracking/grade.py`: void on postponement, the "starter changed after lock" flag, grading of
    suspended games.
  - `scripts/due_check.py` with the MLB constants and its tests.
  - `.github/workflows/tick.yml` and `ci.yml`, copied with names changed.
- **Rehearsal (Q2):** from Feb 19 on exhibition games, writing `rehearsal.jsonl`. Check the
  **verify in spring** items:
  - when probables and lineups appear
  - whether pre-game summaries have `predictor` and odds
  - in-season injury statuses
  - suspended-game ids
- **Done when:** two weeks of rehearsal show at least 95% of games with a final lock inside the
  window, no lock after first pitch, and results stored within one ping of the 3-hour mark.

### M4: Public site (February–March, live by Opening Day, Mar 24–25, 2027)
- **Web:** copy NFL's `web/`, rework `HomePage` (days), `GameCard` (starters), `GamePage`
  (breakdown with park and starters, starter comparison, line score, batting and pitching
  tables), `LiveStats` (inning, outs, runners), standings (divisions plus wild card), `TeamPage`
  (roster groups, rotation), `RosterTable`, and the new **Starters** page. Also update the
  Track record (ESPN projection, void and starter-changed counts), `MethodologyPage`, `README`
  and `sports.ts`.
- **Export:** the hub contract unchanged, plus `starters` on each game and a `starters.json`
  table.
- **Then:** the hub and switcher steps in section 7.

## Verification list

1. `uv run pytest` and `npm --prefix web test` pass. Parsers are tested on the recorded edge cases
   listed in M1.
2. **Backfill sanity:**
   - games per season match the expected counts
   - one starter per side
   - runs = line-score sums
   - no postponed events in the model's games
   - doubleheaders kept as two games
   - 2020–21 seven-inning games carry exposure 7
3. **Backtest:**
   - `uv run python scripts/backtest.py` reproduces `config/backtest_summary.json`
   - the holdout is run once, after tuning
   - base+starter vs base interval is reported
   - always-home, better-record, market and ESPN rows are present
4. **Lock rules** (unit tests):
   - never after first pitch
   - idempotent
   - early within 24 h; final in 60–5 min
   - no lock with `timeValid: false`
   - void on postponement
   - starter-change flag
   - doubleheader game 2
5. **Due check** (unit tests): every reason fires, the 6-hour result back-off holds, and
   `FINAL_CHECK_MINUTES ≥ FINAL_WINDOW_START_MIN`.
6. **Rehearsal (if Q2 is yes):** at least 95% finals in the window. Lock commit times on the
   `data` branch precede first pitch.
7. **Site** at `http://localhost:5177`:
   - pages: home by day and calendar; game page before, during and after a game (box score
     sorts); standings with AL/NL filter and wild-card cut line; team, ratings, starters, Track
     record, methodology
   - phone width, light and dark
   - no console errors
8. **Hub:** `?mlb=http://localhost:5177/` shows today's MLB games and a working card.
9. **First live week:**
   - each day's locks are in `predictions.jsonl` with commit times before first pitch
   - results graded by the next morning
   - the Track record counts match

## Your steps

1. **Review this plan** and answer Q1–Q4 (or accept the recommendations).
2. **Create the GitHub repo** `Keepas3/MLB-Predictor`, **public** and **empty** (no README, license
   or .gitignore, so the first push is clean).
3. **After the go-ahead on the built code, push** `main` and the `data` branch:
   ```powershell
   git -C C:\Projects\mlb-predictor remote add origin https://github.com/Keepas3/MLB-Predictor.git
   ```
   ```powershell
   git -C C:\Projects\mlb-predictor push -u origin main
   ```
   ```powershell
   git -C C:\Projects\mlb-predictor\state push -u origin data
   ```
   If Q2 is yes, this happens around Feb 15 for the rehearsal. Otherwise it happens before Opening Day.
4. **Turn on Pages:** *Settings → Pages → Build and deployment → Source: GitHub Actions*.
5. **Run the Tick workflow once by hand** (*Actions → Tick → Run workflow*, tick "force").
6. **Turn on the pinger:**
   - Create a fine-grained token limited to `MLB-Predictor` with **Actions: Read and write**
     only.
   - Add a cron-job.org job: POST to
     `https://api.github.com/repos/Keepas3/MLB-Predictor/actions/workflows/tick.yml/dispatches`
     with body `{"ref":"main"}` and headers as in the NFL README, **every 10 minutes,
     13:00–07:00 UTC**.
   - Pause it from November to mid-February.
7. **At go-live,** review and push the hub and switcher edits (section 7) in
   `keepas3.github.io`, `nba-predictor` and `nfl-predictor`.
