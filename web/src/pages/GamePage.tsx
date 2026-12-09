import { useState } from "react";
import { Link, useParams, useSearchParams } from "react-router";
import type { BacktestForecast, Forecast, GameDetail, Lock } from "../api";
import { NotFound, useGame, useMeta, usePastGames, useSeasons } from "../api";
import { finalLabel } from "../components/seasons";
import { Breakdown, Starters, startersOf, TeamInjuries } from "../components/Breakdown";
import { ColTip, Failed, GameLinksOut, GradeMark, LockBadge, Loading, TeamLogo, TeamMark, useTeams, WinBar, WinLoss } from "../components/bits";
import { startText } from "../components/GameCard";
import { dateTime, longDate, marginWords, num, parkPct, pct, ptsClass, RUNLINE_TIP, runLine, signed, TOTAL_TIP, totalWords } from "../format";
import { mergeLive, useLiveBox, useLiveScoreboard } from "../live";
import { BoxScore, Decisions, LineScore, LiveSituation, ScoringSummary, TeamStats, WinChanceChart } from "../components/LiveStats";

export function GamePage() {
  const { id = "" } = useParams();
  const [params] = useSearchParams();
  const season = Number(params.get("season")) || null;
  return season ? <PastGame id={id} season={season} /> : <CurrentGame id={id} />;
}

type Tab = "game" | "forecast" | "box";

/** Switches between a game's views, so the page isn't one long scroll. */
function Tabs({ tabs, value, onChange }: { tabs: { key: Tab; label: string }[]; value: Tab; onChange: (t: Tab) => void }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} type="button" role="tab" aria-selected={t.key === value} className={`tab ${t.key === value ? "active" : ""}`} onClick={() => onChange(t.key)}>
          {t.label}
        </button>
      ))}
    </div>
  );
}

/** What a started game's tab shows while ESPN's numbers load or when they won't. */
function BoxStatus({ loading }: { loading: boolean }) {
  return loading
    ? <Loading what="Loading the game stats from ESPN" />
    : <div className="empty">ESPN's game stats aren't available right now. Try again in a minute.</div>;
}

/** The logo and the team's name in a game's header: one link to the team's page. */
function HeroTeam({ abbr, name }: { abbr: string; name: string }) {
  return (
    <Link to={`/team/${abbr}`} className="hero-link">
      <TeamLogo abbr={abbr} size={72} />
      <span className="hero-name">{name}</span>
    </Link>
  );
}

/** The game so far or as it ended: the line score, the decisions, the runs, how the win chance moved, the team numbers. */
function GameView({ box, forecast }: { box: NonNullable<ReturnType<typeof useLiveBox>["data"]>; forecast?: number }) {
  return (
    <>
      <div className="section">
        <LineScore box={box} />
        <Decisions box={box} />
      </div>
      <ScoringSummary box={box} />
      <WinChanceChart box={box} forecast={forecast} />
      <TeamStats box={box} />
    </>
  );
}

/** A finished season's game: the result from our files, the box score from ESPN. */
function PastGame({ id, season }: { id: string; season: number }) {
  const games = usePastGames(season);
  const seasons = useSeasons();
  const teams = useTeams();
  const box = useLiveBox(id, true);
  const [tab, setTab] = useState<Tab>("game");
  const label = seasons.data?.seasons.find((s) => s.season === season)?.label ?? String(season);
  if (games.isLoading) return <Loading />;
  const g = games.data?.games.find((x) => x.id === id);
  if (games.error instanceof NotFound || (games.data && !g)) {
    return <div className="empty">That game isn't in the {label} results. <Link to="/">Today's games</Link></div>;
  }
  if (games.error || !g) return <Failed error={games.error} />;
  const team = (side: "home" | "away") => (
    <div className="hero-team">
      <HeroTeam abbr={g[side]} name={teams[g[side]]?.name ?? g[side]} />
      <div className={`hero-score ${ptsClass(g[`${side}_pts`], g[side === "home" ? "away_pts" : "home_pts"])}`}>{g[`${side}_pts`] ?? ""}</div>
    </div>
  );
  return (
    <section className="game-page">
      <div className="crumbs small">
        <Link to="/">← Back to games</Link>
      </div>
      <header className="game-hero">
        {team("away")}
        <div className="hero-mid">
          <div className="muted">{finalLabel(g.innings, g.sched)} · {longDate(g.date)}</div>
          <div className="muted small">{label} season{g.type === 3 ? " · Postseason" : ""}</div>
          {g.label && <div className="note">{g.label}</div>}
          <GameLinksOut away={g.away} home={g.home} date={g.date} finished />
        </div>
        {team("home")}
      </header>
      <Tabs tabs={[{ key: "game", label: "Game" }, { key: "box", label: "Box score" }]} value={tab} onChange={setTab} />
      {!box.data ? <BoxStatus loading={box.isLoading} /> : tab === "box" ? <BoxScore box={box.data} /> : <GameView box={box.data} />}
      <p className="muted small">This game is from a season before the ones this site forecasts, so there's no forecast or grade for it.</p>
    </section>
  );
}

/** Predicted runs, the run line and the total, under the teams in a game's header. */
function HeroForecast({ f, label, g, sigma }: { f: Forecast | Lock | BacktestForecast; label: string; g: GameDetail; sigma: number }) {
  const rl = runLine(g.home, g.away, f.margin, sigma);
  const name = (a: string) => (a === g.home ? g.teams.home.short : g.teams.away.short);
  return (
    <div className="hero-pred">
      <div className="muted small">{label}</div>
      <div className="hero-pred-score" title="Predicted runs">
        <span className={ptsClass(f.away_pts, f.home_pts, 1)}>{num(f.away_pts, 1)}</span> <span className="rec-sep">-</span>{" "}
        <span className={ptsClass(f.home_pts, f.away_pts, 1)}>{num(f.home_pts, 1)}</span>
      </div>
      <div className="hero-lines small">
        <div className="hero-line">
          <span className="hero-line-label"><ColTip label="Run line" tip={RUNLINE_TIP} /></span>
          <b>{rl.label}</b>
          <span className="muted">{pct(rl.chance)} to cover · {marginWords(g.home, g.away, f.margin, name)}</span>
        </div>
        <div className="hero-line">
          <span className="hero-line-label"><ColTip label="Total" tip={TOTAL_TIP} /></span>
          <b>O/U {num(f.total, 1)}</b>
          <span className="muted">{totalWords(f.total)}</span>
        </div>
      </div>
    </div>
  );
}

function CurrentGame({ id }: { id: string }) {
  const game = useGame(id);
  const meta = useMeta();
  const sigma = meta.data?.sigma ?? 4.4;
  const g0 = game.data;
  const live = useLiveScoreboard(g0?.date ?? null, g0 ? [g0] : undefined);
  const liveEntry = g0 ? live.data?.get(g0.id) : undefined;
  const merged = g0 ? mergeLive(g0, liveEntry) : undefined;
  const box = useLiveBox(id, !!merged && merged.state !== "pre" && !merged.postponed);
  const [tab, setTab] = useState<Tab>("game");

  if (game.isLoading) return <Loading />;
  if (game.error instanceof NotFound) return <div className="empty">No such game this season. <Link to="/">Back to today's games</Link></div>;
  if (game.error || !merged) return <Failed error={game.error} />;
  const g: GameDetail = merged;
  const lock = g.locks.final ?? g.locks.early;
  const started = g.state !== "pre" && !g.postponed;
  // before first pitch the latest forecast; once the game is on, the locked one (the number that gets graded)
  const shown: Forecast | Lock | undefined = started ? (lock ?? g.current ?? undefined) : (g.current ?? lock);
  const bt = !shown ? g.backtest : undefined;
  // a game that has started opens on what is happening; the forecast is one tab over
  const hasForecast = !!shown || !!bt;
  const view: Tab = started ? (tab === "forecast" && !hasForecast ? "game" : tab) : "forecast";
  const shownLabel =
    shown && shown === g.current ? (started ? "Last forecast before first pitch (not locked)" : "Current forecast")
    : lock?.basis === "final" ? "Locked forecast" : "Early locked forecast";
  const tabs: { key: Tab; label: string }[] = [{ key: "game", label: "Game" }, ...(hasForecast ? [{ key: "forecast" as Tab, label: "Forecast" }] : []), { key: "box", label: "Box score" }];
  const starters = shown ? startersOf(shown) : null;
  const when = g.state === "pre" ? `${startText(g)} · ${longDate(g.date)}` : g.postponed ? "Postponed" : `${g.detail ?? "Final"} · ${longDate(g.date)}`;

  return (
    <section className="game-page">
      <div className="crumbs small">
        <Link to="/">← Back to games</Link>
      </div>
      <header className={`game-hero ${started ? "" : "ruled"}`}>
        <div className="hero-team">
          <HeroTeam abbr={g.away} name={g.teams.away.name} />
          {g.records && <div className="small"><WinLoss record={g.records.away} /></div>}
          {started && <div className={`hero-score ${ptsClass(g.away_pts, g.home_pts)}`}>{g.away_pts ?? ""}</div>}
        </div>
        <div className="hero-mid">
          <div className={g.state === "in" ? "live-dot" : "muted"}>{when}</div>
          {g.state === "in" && <LiveSituation situation={liveEntry?.situation} />}
          <div className="muted small">
            {g.neutral ? "Neutral site: " : "at "}{g.venue ?? ""}{g.venue_city ? `, ${g.venue_city}` : ""}
          </div>
          <GameLinksOut away={g.away} home={g.home} date={g.date} finished={g.state === "post" && !g.postponed} />
          {g.label && <div className="note">{g.label}</div>}
          {g.postponed && <div className="small">Called off. A locked forecast stays on record but is not graded; the makeup game is a new game.</div>}
          {shown && <HeroForecast f={shown} label={shownLabel} g={g} sigma={sigma} />}
          {bt && <HeroForecast f={bt} label="What the model said (backtest)" g={g} sigma={sigma} />}
          {!shown && !bt && g.state === "pre" && <div className="muted small">The forecast appears a few days before the game.</div>}
          <LockBadge lock={g.lock} />
          {g.grade && <GradeMark correct={g.grade.correct} />}
        </div>
        <div className="hero-team">
          <HeroTeam abbr={g.home} name={g.teams.home.name} />
          {g.records && <div className="small"><WinLoss record={g.records.home} /></div>}
          {started && <div className={`hero-score ${ptsClass(g.home_pts, g.away_pts)}`}>{g.home_pts ?? ""}</div>}
        </div>
      </header>

      {started && <Tabs tabs={tabs} value={view} onChange={setTab} />}

      {view === "game" && (box.data ? <GameView box={box.data} forecast={(shown ?? bt)?.p_home} /> : <BoxStatus loading={box.isLoading} />)}

      {view === "box" && (box.data ? <BoxScore box={box.data} /> : <BoxStatus loading={box.isLoading} />)}

      {view === "forecast" && (
        <>
          {shown && (
            <>
              <div className="section">
                <h2>Win chance</h2>
                <WinBar pHome={shown.p_home} away={g.away} home={g.home} link />
              </div>
              <div className="section">
                <h2>Why this number</h2>
                <Breakdown steps={shown.steps} home={g.home} away={g.away} margin={shown.margin} total={shown.total} />
                <Starters starters={starters} home={g.home} away={g.away} />
                <p className="muted small">
                  Runs of margin from each layer, and what each adds to the total. Team ratings come from past games' runs, recent ones
                  counting most, each judged against the opponent's strength and the park it was played in.{" "}
                  {"park" in shown && typeof shown.park === "number" && <>Park: {g.venue ?? "this park"} plays at {parkPct(shown.park)} runs against an average park. </>}
                  Home field is one league-wide number, zero at a neutral site. Starting pitchers: each starter against his team's usual
                  rotation, for the innings he is expected to pitch.
                </p>
              </div>
            </>
          )}

          {bt && <BacktestView bt={bt} g={g} />}

          {g.state === "pre" && (
            <div className="section">
              <h2>Injury report</h2>
              <div className="two-col">
                {(["away", "home"] as const).map((s) => <TeamInjuries key={s} team={g[s]} injuries={g.injuries[s]} gameDate={g.date} />)}
              </div>
              <p className="muted small">
                ESPN's latest report, most serious first. The model doesn't use it yet beyond the starting pitchers; it is saved
                with each lock so an injury layer can later be fitted on it.
              </p>
            </div>
          )}

          {lock && <Benchmarks lock={lock} home={g.home} away={g.away} sigma={sigma} />}

          {g.current && (
            <div className="section">
              <h2>Team ratings</h2>
              <div className="scroll-x">
                <table className="table compact">
                  <thead>
                    <tr>
                      <th />
                      <th className="num"><ColTip label="Net" tip="Runs of margin per game against an average team in an average park: offense plus defense." /></th>
                      <th className="num"><ColTip label="Offense" tip="Runs scored per game above an average team, against average pitching and defense in an average park." /></th>
                      <th className="num"><ColTip label="Defense" tip="Runs kept off the board per game compared with an average team: pitching and fielding together. Higher is better." /></th>
                      <th className="num">Record</th>
                    </tr>
                  </thead>
                  <tbody>
                    {(["away", "home"] as const).map((s) => {
                      const t = g.current!.teams[s];
                      return (
                        <tr key={s}>
                          <td><TeamMark abbr={s === "home" ? g.home : g.away} link /></td>
                          <td className="num">{signed(t.net, 2)}</td>
                          <td className="num">{signed(t.off, 2)}</td>
                          <td className="num">{signed(t.def, 2)}</td>
                          <td className="num"><WinLoss record={t.record} /></td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </div>
          )}
        </>
      )}
    </section>
  );
}

/** A game from before the site went live: what the model said walking forward through the season. */
function BacktestView({ bt, g }: { bt: BacktestForecast; g: GameDetail }) {
  return (
    <div className="section">
      <h2>What the model said</h2>
      <WinBar pHome={bt.p_home} away={g.away} home={g.home} link />
      <p className="muted small">
        This game is from before the site's live forecasts. The model was replayed through the season using only what was known
        the day before each game (the backtest), so this is the number it would have given.
        {bt.park != null && <> The park played at {parkPct(bt.park)} runs.</>}
        {(bt.starter_runs.home != null || bt.starter_runs.away != null) && (
          <> Starting pitchers: {g.away} {signed(bt.starter_runs.away ?? 0, 2)} and {g.home} {signed(bt.starter_runs.home ?? 0, 2)} runs allowed against their usual rotations.</>
        )}{" "}
        Records then: {g.away} {bt.records.away}, {g.home} {bt.records.home}.
      </p>
      {(bt.market_p_home != null || bt.espn_home != null) && (
        <div className="scroll-x">
          <table className="table compact">
            <thead>
              <tr><th /><th className="num"><span className="team-mark"><TeamLogo abbr={g.home} size={16} />{g.home} wins</span></th></tr>
            </thead>
            <tbody>
              <tr><td>This model</td><td className="num">{pct(bt.p_home)}</td></tr>
              {bt.espn_home != null && <tr><td>ESPN projection</td><td className="num">{pct(bt.espn_home)}</td></tr>}
              {bt.market_p_home != null && <tr><td>Betting market (closing moneyline)</td><td className="num">{pct(bt.market_p_home)}</td></tr>}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

function Benchmarks({ lock, home, away, sigma }: { lock: Lock; home: string; away: string; sigma: number }) {
  const b = lock.benchmarks ?? ({} as Lock["benchmarks"]);
  const market = b.market_p_home ?? marketProb(b);
  return (
    <div className="section">
      <h2>Locked forecast and benchmarks</h2>
      <p className="muted small">
        {lock.basis === "final" ? "Final" : "Early"} lock at {dateTime(lock.locked_at)} (model {lock.model_version}).
      </p>
      <div className="scroll-x">
        <table className="table compact">
          <thead>
            <tr>
              <th />
              <th className="num"><span className="team-mark"><TeamLogo abbr={home} size={16} />{home} wins</span></th>
              <th className="num"><ColTip label="Run line" tip={RUNLINE_TIP} /></th>
              <th className="num"><ColTip label="Total" tip={TOTAL_TIP} /></th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td>This model</td>
              <td className="num">{pct(lock.p_home)}</td>
              <td className="num">{(() => { const rl = runLine(home, away, lock.margin, sigma); return `${rl.label} (${pct(rl.chance)})`; })()}</td>
              <td className="num">{num(lock.total)}</td>
            </tr>
            {b.espn_home != null && (
              <tr><td><ColTip label="ESPN projection" tip="ESPN's own matchup predictor, captured at lock time." /></td><td className="num">{pct(b.espn_home)}</td><td className="num">–</td><td className="num">–</td></tr>
            )}
            {market != null && (
              <tr>
                <td>Betting market{b.market_provider ? ` (${b.market_provider})` : ""}</td>
                <td className="num">{pct(market)}</td>
                <td className="num">–</td>
                <td className="num">{num(b.market_total)}</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** The moneyline's home win chance with the bookmaker's margin taken out. */
function marketProb(b: Lock["benchmarks"]): number | null {
  const p = (ml: number | null) => (ml == null || ml === 0 ? null : ml > 0 ? 100 / (ml + 100) : -ml / (-ml + 100));
  const h = p(b.ml_home), a = p(b.ml_away);
  return h !== null && a !== null && h + a > 0 ? h / (h + a) : null;
}
