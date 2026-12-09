import { Link } from "react-router";
import type { GameSummary } from "../api";
import { useMeta } from "../api";
import { dayLabel, etDate, num, pct, ptsClass, runLine, tipTime, totalWords } from "../format";
import { GradeMark, HighlightsLink, LockBadge, TeamLogo, TeamName, WinBar } from "./bits";
import { usePageIds } from "./players";

/** "G. Cole": a pitcher's name short enough for a card. */
export function shortName(name: string | null | undefined): string {
  if (!name) return "TBD";
  const parts = name.split(" ");
  return parts.length > 1 ? `${parts[0][0]}. ${parts.slice(1).join(" ")}` : name;
}

/** The time a game shows before it starts: its first pitch, or "TBD" while ESPN has only a placeholder. */
export function startText(g: Pick<GameSummary, "tip" | "time_valid" | "label">): string {
  if (!g.tip || g.time_valid === false) return /game 2/i.test(g.label ?? "") ? "After game 1" : "TBD";
  return tipTime(g.tip);
}

/** The tile opens the game; its team names and logos open the teams' pages. `season`: a finished season's game, whose page is the box score. `dated`: the header names the day as well
 * as the first-pitch time ("Tue, Jul 14 · 7:05 PM · Final"), for lists that span several days. */
export function GameCard({ g, season, dated = false }: { g: GameSummary; season?: number; dated?: boolean }) {
  const f = g.forecast;
  const meta = useMeta();
  const pages = usePageIds();
  const sigma = meta.data?.sigma ?? 4.4;
  const started = g.state !== "pre" && !g.postponed;
  const status = g.postponed ? "Postponed" : g.state === "pre" ? startText(g) : g.detail ?? (g.state === "post" ? "Final" : "Live");
  // a live game's inning says all there is to say; a finished game without a time on file skips it
  const time = g.tip && g.time_valid !== false ? tipTime(g.tip) : g.state === "pre" ? startText(g) : null;
  const when = dated && g.state !== "in"
    ? [dayLabel(g.date, etDate()), time, g.state === "post" ? status : null].filter(Boolean).join(" · ")
    : status;
  const href = season ? `/game/${g.id}?season=${season}` : `/game/${g.id}`;
  const rl = f ? runLine(g.home, g.away, f.margin, sigma) : null;
  return (
    <article className={`game-card state-${g.state} ${g.postponed ? "postponed" : ""}`}>
      {g.has_page && <Link to={href} className="card-link" aria-label={`${g.away} at ${g.home}, ${season ? "box score" : "details"}`} />}
      <header className="game-card-head">
        <span className={g.state === "in" ? "live-dot" : "muted"}>{when}</span>
        <span className="head-right">
          {g.label ? <span className="note">{g.label}</span> : g.neutral ? <span className="note">Neutral site</span> : null}
          {g.state === "post" && !g.postponed && <HighlightsLink away={g.away} home={g.home} date={g.date} compact className="card-team-link" />}
          <LockBadge lock={g.lock} />
        </span>
      </header>
      <div className="matchup">
        {started && f && (
          <div className="team-row col-labels muted" aria-hidden>
            <span /><span /><span className="pred">Forecast</span><span className="score">Runs</span>
          </div>
        )}
        {(["away", "home"] as const).map((side) => {
          const abbr = side === "home" ? g.home : g.away;
          const pts = side === "home" ? g.home_pts : g.away_pts;
          const other = side === "home" ? g.away_pts : g.home_pts;
          const pred = f ? (side === "home" ? f.home_pts : f.away_pts) : null;
          const otherPred = f ? (side === "home" ? f.away_pts : f.home_pts) : null;
          const winning = started && pts !== null && other !== null && pts > other;
          const sp = g.starters?.[side];
          return (
            <div className={`team-row ${winning ? "leading" : ""}`} key={side}>
              <Link to={`/team/${abbr}`} className="card-team-link" tabIndex={-1} aria-hidden><TeamLogo abbr={abbr} size={28} /></Link>
              <span className="team-name">
                <Link to={`/team/${abbr}`} className="card-team-link"><TeamName abbr={abbr} /></Link>
                {side === "home" && !g.neutral && <span className="muted small"> home</span>}
                <span className="sp-line muted small" title={sp?.name ? `Starting pitcher: ${sp.name}` : "Starting pitcher not announced yet"}>
                  {sp?.name ? (
                    sp.id && pages?.has(sp.id)
                      ? <Link to={`/player/${sp.id}`} className="card-team-link">{shortName(sp.name)}</Link>
                      : shortName(sp.name)
                  ) : "SP TBD"}
                </span>
              </span>
              <span className={`pred ${ptsClass(pred, otherPred, 1)}`} title="Predicted runs">{pred !== null ? num(pred, 1) : ""}</span>
              <span className={`score ${started ? ptsClass(pts, other) : ""}`}>{started && pts !== null ? pts : ""}</span>
            </div>
          );
        })}
      </div>
      {f && !g.postponed ? (
        <>
          <WinBar pHome={f.p_home} away={g.away} home={g.home} />
          <footer className="game-card-foot">
            {rl && (
              <span title={`Run line: ${pct(rl.chance)} chance that ${rl.team} wins by 2 or more`}>
                <span className="foot-label">Run line </span>{rl.label} <span className="muted">{pct(rl.chance)}</span>
              </span>
            )}
            <span title={`Total (over/under): ${totalWords(f.total)}`}><span className="foot-label">Total </span>O/U {num(f.total, 1)}</span>
            {g.grade && <GradeMark correct={g.grade.correct} />}
          </footer>
        </>
      ) : (
        <footer className="game-card-foot muted small">
          {g.postponed ? "Postponed: no result, nothing to grade. A makeup is a new game."
            : season ? "Before this site's forecasts · open for the box score"
            : g.state === "post" ? "Before this site's forecasts · open for the box score"
            : "Forecast appears a few days before the game"}
        </footer>
      )}
    </article>
  );
}
