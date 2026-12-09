import { useState, type ReactNode } from "react";
import { Link, useSearchParams } from "react-router";
import type { Division, FormGame, GameSummary, League, NextGame, StandingRow } from "../api";
import { NotFound, useDay, useDaysIndex, useMeta, usePastStandings, useStandings } from "../api";
import { Calendar, dayHref, ViewSwitch, type CalendarView } from "../components/Calendar";
import { shortName, startText } from "../components/GameCard";
import { pastGameLink, SeasonSelect, useSeasonParam } from "../components/seasons";
import { NewsSection } from "../components/News";
import { PlayerName } from "../components/players";
import {
  asLeague, ColTip, Failed, GradeMark, HighlightsLink, LeagueSwitch, LockBadge, Loading, useFold, TeamLogo, TeamMark, TeamName, WinLoss,
} from "../components/bits";
import {
  dayLabel, etDate, longDate, minus, num, parseStreak, pct, ptsClass, RUNLINE_TIP, runLine, shortDate, TOTAL_TIP, tipTime, weekdayOrDate,
} from "../format";
import { mergeLive, useLiveScoreboard } from "../live";

/** Today plus the next few game days get a tab each (and the last day with games, for its results). */
const UPCOMING_DAYS = 4;

/** The home page: the news, the last day's results and the next few days of games, then the standings.
 * There is no Games tab in the menu: this section is the way in to every day's page. */
export function HomePage() {
  const meta = useMeta();
  return (
    <section className="home">
      <h1>MLB {meta.data?.season_label ?? ""}</h1>
      <NewsSection />
      <UpcomingGames />
      <Standings />
    </section>
  );
}

/** Between seasons: when spring training and Opening Day are, from the schedule on file. */
function OffSeason() {
  const meta = useMeta();
  const m = meta.data;
  if (!m || (m.phase !== "offseason" && m.phase !== "preseason")) return null;
  return (
    <p className="offseason muted">
      The {m.season_label} season is over.
      {m.next_spring && <> Spring training starts {longDate(m.next_spring)}</>}
      {m.next_regular && <>{m.next_spring ? "; " : " "}Opening Day is {longDate(m.next_regular)}</>}
      {(m.next_spring || m.next_regular) && "."} Forecasts for the new season appear a few days before each game, once the
      starting pitchers are announced.
    </p>
  );
}

function UpcomingGames() {
  const index = useDaysIndex();
  const meta = useMeta();
  const today = etDate();
  const all = index.data?.days ?? [];
  // games that day: a count, null when it's on the schedule but further out than the coming week
  const count = new Map(all.map((d) => [d.date, d.games]));
  const upcoming = all.filter((d) => d.date >= today && (d.games ?? 0) > 0).slice(0, UPCOMING_DAYS);
  const recent = [...all].reverse().find((d) => d.date < today && (d.games ?? 0) > 0);
  const days = recent ? [recent, ...upcoming] : upcoming;
  const [view, setView] = useState<CalendarView>("days");
  const [picked, setPicked] = useState<string | null>(null);
  // open on today (or the next game day); the last day's results are a click away
  const fallback = upcoming[0]?.date ?? recent?.date ?? null;
  const pickable = view === "days" ? days.some((d) => d.date === picked) : !!picked && count.has(picked);
  const selected = pickable ? picked : fallback;
  const loaded = selected !== null && typeof count.get(selected) === "number";
  const day = useDay(loaded ? selected : null);
  // shown or folded away (remembered on this device); folded, nothing polls for live scores
  const [open, toggle] = useFold("games-open");
  const live = useLiveScoreboard(open && loaded && selected <= today ? selected : null, day.data?.games);
  const games = (day.data?.games ?? []).map((g) => mergeLive(g, live.data?.get(g.id)));
  const sigma = meta.data?.sigma ?? 4.4;

  return (
    <div className="section">
      <div className="section-head">
        <h2>
          <button type="button" className="fold" aria-expanded={open} aria-controls="games-body" onClick={toggle} title={open ? "Hide games" : "Show games"}>
            <span className="fold-chevron" aria-hidden>▾</span>Games
          </button>
        </h2>
        <div className="games-tools">
          {open ? (
            <>
              <ViewSwitch view={view} onChange={setView} />
              <Link to={loaded ? dayHref(selected, view) : "/games"} className="small wide-only">Any date or past season →</Link>
            </>
          ) : (
            upcoming[0] && (
              <span className="muted small">
                <TabName date={upcoming[0].date} today={today} />: {upcoming[0].games} {upcoming[0].games === 1 ? "game" : "games"}
              </span>
            )
          )}
        </div>
      </div>
      {open && (
        <div id="games-body">
          {index.isLoading && <Loading what="Loading games" />}
          {index.error && <Failed error={index.error} />}
          {index.data && upcoming.length === 0 && <OffSeason />}
          {index.data && view === "days" && days.length === 0 && (
            <p className="muted">No games scheduled in the coming days. <Link to="/games">Browse by date</Link></p>
          )}
          {view === "days" && days.length > 0 && (
            <div className="day-tabs" role="group" aria-label="Game day">
              {days.map((d) => (
                <button
                  key={d.date}
                  type="button"
                  className={`day-tab ${d.date === selected ? "active" : ""}`}
                  aria-pressed={d.date === selected}
                  onClick={() => setPicked(d.date)}
                >
                  <span className="day-tab-name"><TabName date={d.date} today={today} /></span>
                  <span className="day-tab-count">{d.games} {d.games === 1 ? "game" : "games"}</span>
                </button>
              ))}
            </div>
          )}
          {view !== "days" && all.length > 0 && (
            <Calendar
              key={view}
              view={view}
              count={count}
              first={all[0].date}
              last={all[all.length - 1].date}
              today={today}
              selected={selected}
              onPick={setPicked}
            />
          )}
          {view !== "days" && selected && (
            <h3 className="cal-picked">
              {longDate(selected)}
              {loaded && <Link to={dayHref(selected, view)} className="small">Open the day →</Link>}
            </h3>
          )}
          {selected && !loaded && count.get(selected) === null && (
            <p className="muted">Games are on the schedule for this day. Matchups and forecasts appear here about a week ahead.</p>
          )}
          {selected && day.isLoading && <Loading what="Loading games" />}
          {day.error && !(day.error instanceof NotFound) && <Failed error={day.error} />}
          {games.length > 0 && <GamesTable games={games} sigma={sigma} />}
          {games.length > 0 && (
            <p className="muted small">
              Forecasts update with each run of the model (new probable starters, results, injuries) until they lock 60 to 5
              minutes before first pitch. Click a game's time for the reasons behind its number and the box score, a team for its
              page, or a pitcher for his.
            </p>
          )}
        </div>
      )}
    </div>
  );
}

/** "Yesterday", "Today", "Tomorrow", else "Sat, Dec 5" (just "Sat 5" on phones). */
function TabName({ date, today }: { date: string; today: string }) {
  if (Math.abs(Date.parse(date) - Date.parse(today)) <= 864e5) return <>{dayLabel(date, today)}</>;
  const d = new Date(`${date}T12:00:00Z`);
  const weekday = d.toLocaleDateString(undefined, { weekday: "short", timeZone: "UTC" });
  return (
    <>
      {weekday}
      <span className="wide-only">, {shortDate(date)}</span>
      <span className="narrow-only"> {d.getUTCDate()}</span>
    </>
  );
}

/** One day's games as a table: live first, then by first pitch, finished last. */
export function GamesTable({ games, sigma }: { games: GameSummary[]; sigma: number }) {
  const anyStarted = games.some((g) => g.state !== "pre" && !g.postponed);
  const order = { in: 0, pre: 1, post: 2 } as const;
  const sorted = [...games].sort((a, b) => order[a.state] - order[b.state] || (a.tip ?? "").localeCompare(b.tip ?? "") || a.id.localeCompare(b.id));
  return (
    <div className="scroll-x">
      <table className="table compact games-table">
        <thead>
          <tr>
            <th><ColTip label="Time" tip="First pitch, in your time zone. Once a game starts: the inning (Top 5th, Bot 9th), then Final (Final/10 after 10 innings)." /></th>
            <th><ColTip label="Game" tip="Away team first, home team second (on phones, the away team is on top), each with its starting pitcher. Click a team or pitcher for his page; click the time or the forecast for the game." /></th>
            {anyStarted && <th className="num"><ColTip label="Score" tip="The live or final score in runs, away team first." /></th>}
            <th className="num"><ColTip label="Forecast" tip="Our predicted runs for each team, away team first." /></th>
            <th><ColTip label={<><span className="wide-only">Win chance</span><span className="narrow-only">Win</span></>} tip="The team we favour, and its chance to win." /></th>
            <th className="num wide-only"><ColTip label="Run line" tip={RUNLINE_TIP} /></th>
            <th className="num wide-only"><ColTip label="Total" tip={TOTAL_TIP} /></th>
            <th className="wide-only" aria-label="Lock or result" />
          </tr>
        </thead>
        <tbody>
          {sorted.map((g) => <GameRow key={g.id} g={g} showScore={anyStarted} sigma={sigma} />)}
        </tbody>
      </table>
    </div>
  );
}

/** A team in the games table, with its starting pitcher under it: the team opens its page, the pitcher his. */
function MatchupSide({ abbr, sp }: { abbr: string; sp?: { id: string | null; name: string | null } | null }) {
  return (
    <span className="matchup-side">
      <Link to={`/team/${abbr}`} className="team-mark team-link">
        <TeamLogo abbr={abbr} size={20} />
        <span className="wide-only team-mark-text"><TeamName abbr={abbr} /></span>
        <span className="narrow-only team-mark-text">{abbr}</span>
      </Link>
      <span className="sp-line muted small">
        {sp?.name ? <PlayerName id={sp.id} name={shortName(sp.name)} /> : "SP TBD"}
      </span>
    </span>
  );
}

/** "4-3" on one line; on phones the two numbers stack beside the stacked teams. `digits`: 1 for predicted runs. */
function Pair({ away, home, digits = 0 }: { away: number; home: number; digits?: number }) {
  return (
    <span className="pair">
      <span className={ptsClass(away, home, digits)}>{num(away, digits)}</span>
      <span className="pair-sep rec-sep">-</span>
      <span className={ptsClass(home, away, digits)}>{num(home, digits)}</span>
    </span>
  );
}

function GameRow({ g, showScore, sigma }: { g: GameSummary; showScore: boolean; sigma: number }) {
  const f = g.postponed ? undefined : g.forecast;
  const started = g.state !== "pre" && !g.postponed;
  const fav = f ? (f.p_home >= 0.5 ? g.home : g.away) : null;
  const status = g.postponed ? "Postponed" : g.state === "pre" ? startText(g) : g.detail ?? (g.state === "post" ? "Final" : "Live");
  const rl = f ? runLine(g.home, g.away, f.margin, sigma) : null;
  // the time and the numbers open the game; the teams open their own pages
  const toGame = (children: ReactNode, label?: string) =>
    g.has_page ? <Link to={`/game/${g.id}`} className="game-link" aria-label={label}>{children}</Link> : children;
  return (
    <tr className={g.postponed ? "postponed-row" : ""}>
      <td className={`nowrap status-cell ${g.state === "in" ? "live-dot" : "muted"}`}>
        {toGame(<>{status}{g.has_page && <span className="game-link-arrow" aria-hidden> ›</span>}</>, `${status}: ${g.away} at ${g.home}, game details`)}
      </td>
      <td className="nowrap">
        <span className="matchup-teams">
          <MatchupSide abbr={g.away} sp={g.starters?.away} />
          <span className="muted at"> {g.neutral ? "vs" : "@"} </span>
          <MatchupSide abbr={g.home} sp={g.starters?.home} />
        </span>
        {g.label && <span className="muted small game-note"> {g.label}</span>}
      </td>
      {showScore && (
        <td className="num score-cell">{started && g.away_pts !== null && g.home_pts !== null ? toGame(<Pair away={g.away_pts} home={g.home_pts} />) : ""}</td>
      )}
      <td className="num">{f ? toGame(<Pair away={f.away_pts} home={f.home_pts} digits={1} />) : "–"}</td>
      <td className="nowrap">
        {f && fav ? <><TeamMark abbr={fav} size={18} className="fav-mark" link /> {pct(Math.max(f.p_home, 1 - f.p_home))}</> : <span className="muted">–</span>}
      </td>
      <td className="num wide-only nowrap" title={rl ? `${pct(rl.chance)} chance that ${rl.team} wins by 2 or more` : undefined}>
        {rl ? <>{rl.label} <span className="muted small">{pct(rl.chance)}</span></> : "–"}
      </td>
      <td className="num wide-only">{f ? num(f.total, 1) : "–"}</td>
      <td className="wide-only nowrap">
        {g.grade ? <GradeMark correct={g.grade.correct} /> : <LockBadge lock={g.lock} />}
        {g.state === "post" && !g.postponed && <> <HighlightsLink away={g.away} home={g.home} date={g.date} compact /></>}
      </td>
    </tr>
  );
}

function Standings() {
  const { past, current, seasons, setSeason } = useSeasonParam();
  const now = useStandings();
  const old = usePastStandings(past?.season ?? null);
  const standings = past ? old : now;
  const [params, setParams] = useSearchParams();
  const league = asLeague(params.get("league"));
  const setLeague = (c: string) => {
    const next = new URLSearchParams(params);
    if (c) next.set("league", c);
    else next.delete("league");
    setParams(next, { replace: true });
  };
  const today = etDate();
  const season = past?.season ?? null;
  const leagues = (standings.data?.leagues ?? []).filter((c) => !league || leagueAbbr(c) === league);
  return (
    <>
      <div className="section-head standings-head">
        <h2 className="page-section">{past ? `${past.label} final standings` : "Standings"}</h2>
        <div className="filters">
          <LeagueSwitch value={league} onChange={setLeague} />
          <SeasonSelect value={season} seasons={seasons} current={current} onChange={setSeason} label="Standings season" />
        </div>
      </div>
      {standings.isLoading && <Loading what="Loading standings" />}
      {standings.error && <Failed error={standings.error} />}
      {standings.data && (
        <p className="muted small swipe-hint narrow-only">
          Swipe a table sideways for each team's {past ? "postseason finish" : "next game"}.
        </p>
      )}
      {leagues.map((c) => (
        <div className="section" key={c.name}>
          <h3 className="conf-title">{leagueAbbr(c)}<span className="muted small"> {c.name}</span></h3>
          {c.divisions.map((d) => <DivisionTable key={d.name} d={d} today={today} season={season} />)}
          {c.wild_card.length > 0 && <WildCardTable league={c} />}
        </div>
      ))}
      {standings.data && (
        <p className="muted small legend">
          GB is games behind the division leader. Six teams from each league make the postseason: the three division winners
          and three wild cards, the best other records; the two best division winners skip the wild-card round.
          {past
            ? " Form: the last ten regular-season games, oldest on the left. Postseason: how far the team went. Final standings from ESPN."
            : " Form: the last ten games, oldest on the left. Next: this team's chance to win its next game. Standings from ESPN."}
        </p>
      )}
    </>
  );
}

/** "AL" or "NL" from ESPN's league name. */
function leagueAbbr(l: League): string {
  if (l.abbr === "AL" || l.abbr === "NL") return l.abbr;
  return l.name.startsWith("American") ? "AL" : l.name.startsWith("National") ? "NL" : (l.abbr ?? l.name);
}

function DivisionTable({ d, today, season }: { d: Division; today: string; season: number | null }) {
  return (
    <div className="division">
      <h4>{d.short || d.name}</h4>
      <div className="scroll-x">
        <table className="table compact standings-table">
          <thead>
            <tr>
              <th className="sticky-2">Team</th>
              <th className="num"><ColTip label="W" tip={past(season, "Regular-season wins.", "Wins this season.")} /></th>
              <th className="num"><ColTip label="L" tip={past(season, "Regular-season losses.", "Losses this season.")} /></th>
              <th className="num wide-only"><ColTip label="Pct" tip="Winning percentage: the share of its games the team has won, as baseball writes it (.550 is 55%)." /></th>
              <th className="num"><ColTip label="GB" tip="Games behind the division leader: the gap in wins plus the gap in losses, divided by 2. A dash means this team leads." /></th>
              <th className="num wide-lg"><ColTip label="RS" tip="Runs scored." /></th>
              <th className="num wide-lg"><ColTip label="RA" tip="Runs allowed." /></th>
              <th className="num wide-only"><ColTip label="Diff" tip="Run differential: runs scored minus runs allowed. Often a better guide to a team's strength than its record." /></th>
              <th className="num wide-lg"><ColTip label="Home" tip="Record in home games." /></th>
              <th className="num wide-lg"><ColTip label="Road" tip="Record in away games." /></th>
              <th className="num wide-lg"><ColTip label="L10" tip="Record in the last ten games." /></th>
              <th className="num wide-lg"><ColTip label="Strk" tip={<>Streak: the {season ? "closing" : "current"} run of straight wins (<b>▲</b>) or losses (<b>▼</b>).</>} /></th>
              <th><ColTip label="Form" tip={`The last ten ${season ? "regular-season " : ""}games, oldest on the left: W win, L loss. Point at a box for the score; click it to open that game.`} /></th>
              {season ? (
                <th><ColTip label="Postseason" tip="How far the team went in the postseason, or a dash for missing it." /></th>
              ) : (
                <th><ColTip label="Next" tip="The next game (vs = at home, @ = away), when it is, and this team's chance to win it according to our forecast." /></th>
              )}
            </tr>
          </thead>
          <tbody>
            {d.teams.map((t) => <StandingsRow key={t.abbr} t={t} today={today} season={season} />)}
          </tbody>
        </table>
      </div>
    </div>
  );
}

/** The league's wild-card race: everyone but the division leaders, a line under the last spot. */
function WildCardTable({ league }: { league: League }) {
  const rows = new Map(league.divisions.flatMap((d) => d.teams.map((t) => [t.abbr, t] as const)));
  const cut = league.wild_card.findIndex((r) => !r.in);
  return (
    <div className="division">
      <h4>Wild card</h4>
      <div className="scroll-x">
        <table className="table compact standings-table wildcard-table">
          <thead>
            <tr>
              <th className="sticky-2">Team</th>
              <th className="num">W</th>
              <th className="num">L</th>
              <th className="num wide-only">Pct</th>
              <th className="num"><ColTip label="WCGB" tip="Wild-card games behind: how far the team trails the last wild-card spot. For a team holding a spot, a plus sign shows its lead over the first team out." /></th>
            </tr>
          </thead>
          <tbody>
            {league.wild_card.slice(0, 9).map((r, i) => {
              const t = rows.get(r.abbr);
              return (
                <tr key={r.abbr} className={i === cut ? "cut-playoff" : ""}>
                  <td className="nowrap sticky-2">
                    <Link to={`/team/${r.abbr}`} className="team-cell">
                      <TeamLogo abbr={r.abbr} />
                      <span className="wide-only">{t?.name ?? r.abbr}</span>
                      <span className="narrow-only">{r.abbr}</span>
                    </Link>
                  </td>
                  <td className="num rec-w">{t?.wins}</td>
                  <td className="num rec-l">{t?.losses}</td>
                  <td className="num wide-only">{t?.pct ?? ""}</td>
                  <td className="num">{r.wc_gb === null ? "–" : r.wc_gb < 0 ? `+${num(-r.wc_gb, 1).replace(".0", "")}` : r.wc_gb === 0 ? "–" : num(r.wc_gb, 1).replace(".0", "")}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const past = (season: number | null, then: string, now: string) => (season ? then : now);

/** ▲ 3 for three straight wins, ▼ 2 for two straight losses (spelled out for screen readers). */
function Streak({ s }: { s: string | null }) {
  const st = parseStreak(s);
  if (!st) return <span className="muted">–</span>;
  const word = st.result === "W" ? "Won" : st.result === "L" ? "Lost" : "Tied";
  const words = `${word} ${st.n} in a row`;
  return (
    <span className={`streak ${st.result === "W" ? "streak-won" : st.result === "L" ? "streak-lost" : ""}`} title={words}>
      <span className="streak-arrow" aria-hidden>{st.result === "W" ? "▲" : st.result === "L" ? "▼" : "="}</span>
      <span aria-hidden>{st.n}</span>
      <span className="visually-hidden">{words}</span>
    </span>
  );
}

function StandingsRow({ t, today, season }: { t: StandingRow; today: string; season: number | null }) {
  return (
    <tr className={t.clincher && t.clincher !== "e" ? "in-playoffs" : ""}>
      <td className="nowrap sticky-2">
        <Link to={`/team/${t.abbr}`} className="team-cell">
          <TeamLogo abbr={t.abbr} />
          <span className="wide-only">{t.name}</span>
          <span className="narrow-only">{t.abbr}</span>
        </Link>
        {t.clincher && <span className="clincher muted small" title={clincherWords(t.clincher)}> {t.clincher}</span>}
      </td>
      <td className="num rec-w">{t.wins}</td>
      <td className="num rec-l">{t.losses}</td>
      <td className="num wide-only">{t.pct ?? ""}</td>
      <td className="num">{minus(t.gb)}</td>
      <td className="num wide-lg">{t.rf ?? ""}</td>
      <td className="num wide-lg">{t.ra ?? ""}</td>
      <td className={`num wide-only ${Number(t.diff) > 0 ? "pos-text" : Number(t.diff) < 0 ? "neg-text" : ""}`}>{minus(t.diff)}</td>
      <td className="num wide-lg"><WinLoss record={t.home} /></td>
      <td className="num wide-lg"><WinLoss record={t.road} /></td>
      <td className="num wide-lg"><WinLoss record={t.last10} /></td>
      <td className="num wide-lg"><Streak s={t.streak} /></td>
      <td className="nowrap"><Form games={t.form ?? []} season={season} /></td>
      {season ? (
        <td className="nowrap"><Finish result={t.postseason} /></td>
      ) : (
        <td className="nowrap">{t.next ? <Next g={t.next} today={today} /> : <span className="muted">–</span>}</td>
      )}
    </tr>
  );
}

/** ESPN's clinch marks: z (best record in the league), y (division), w/x (a postseason spot), e (eliminated). */
function clincherWords(c: string): string {
  return ({ z: "Clinched the league's best record", y: "Clinched the division", x: "Clinched a postseason spot", w: "Clinched a wild card", e: "Eliminated from the postseason" } as Record<string, string>)[c] ?? c;
}

/** A past season's postseason finish; the World Series winner gets a trophy. */
function Finish({ result }: { result?: string }) {
  if (!result) return <span className="muted">–</span>;
  return result === "Won World Series" ? <span className="finish-champion"><span aria-hidden>🏆 </span>Won World Series</span> : <span>{result}</span>;
}

function Form({ games, season }: { games: FormGame[]; season: number | null }) {
  if (!games.length) return <span className="muted">–</span>;
  return (
    <span className="form">
      {games.map((g) => {
        const verb = g.result === "W" ? "won" : g.result === "L" ? "lost" : "tied";
        const label = `${shortDate(g.date)}: ${verb} ${g.score.replace("-", "–")} ${g.home ? "vs" : "at"} ${g.opp}`;
        return (
          <Link
            key={g.id}
            to={season ? pastGameLink(g.id, season) : g.has_page ? `/game/${g.id}` : `/day/${g.date}`}
            className={`form-box form-${g.result}`}
            title={label}
            aria-label={label}
          >
            {g.result}
          </Link>
        );
      })}
    </span>
  );
}

function Next({ g, today }: { g: NextGame; today: string }) {
  const when = g.state === "in" ? "Live" : g.date === today ? tipTime(g.tip) : weekdayOrDate(g.date, today);
  return (
    <Link to={g.has_page ? `/game/${g.id}` : `/day/${g.date}`} className="next-game">
      <span className="next-opp">{g.home ? "vs" : "@"} <TeamMark abbr={g.opp} size={16} /></span>
      <span className={`next-when small ${g.state === "in" ? "live-dot" : "muted"}`}>{when}</span>
      {g.p_win !== null && <span className="next-p" title={`Chance to win: ${pct(g.p_win)}`}>{pct(g.p_win)}</span>}
    </Link>
  );
}
