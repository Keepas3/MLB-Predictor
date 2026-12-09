// Stat categories, columns and small pieces shared by the Players page, player pages and team pages.
import { useState, type ReactNode } from "react";
import { Link } from "react-router";
import type { BattingTotals, PitchingTotals } from "../api";
import { usePlayers } from "../api";
import { rate3, signed } from "../format";
import { ColTip, StatusPill, TeamMark } from "./bits";

/** Batting and pitching numbers under one type: a row only fills the half its category reads. */
export type Totals = BattingTotals & PitchingTotals & { value?: number; exp_ip?: number };

/** A row on the Players page or a team page. */
export interface PlayerRow extends Totals {
  id: string;
  name: string | null;
  team: string | null;
  teams?: string[];
  pos: string | null;
  throws?: string;
  status?: string;
}

const whole = (x: number | undefined | null) => (x == null ? "0" : String(x));
const fixed = (digits: number) => (x: number | null | undefined) => (x == null ? "–" : x.toFixed(digits));

export interface Col {
  key: string;
  label: string;
  tip: ReactNode;
  value: (t: Totals) => number | null;
  show: (t: Totals) => string;
  /** a rate: ranked only with enough volume, `perGame` of `stat` for each game his team has played */
  min?: { stat: "pa" | "outs"; perGame: number; what: string };
  /** lower is better (ERA, WHIP): the first click sorts low to high */
  low?: boolean;
  wide?: boolean;
}

/** A counting stat: summed over games. */
const count = (key: keyof Totals, label: string, tip: ReactNode, extra: Partial<Col> = {}): Col => ({
  key, label, tip, value: (t) => (t[key] as number | undefined) ?? 0, show: (t) => whole(t[key] as number | undefined), ...extra,
});

// MLB's qualifying minimums: 3.1 plate appearances a team game for batting titles, one inning (three outs) for ERA
const PA_MIN = { stat: "pa" as const, perGame: 3.1, what: "3.1 plate appearances" };
const IP_MIN = { stat: "outs" as const, perGame: 3, what: "one inning" };

const rate = (key: "avg" | "obp" | "slg" | "ops", label: string, tip: string): Col => ({
  key, label, tip, value: (t) => t[key] ?? null, show: (t) => rate3(t[key]), min: PA_MIN,
});

export interface Category {
  key: "batting" | "pitching";
  label: string;
  /** the default sort */
  sort: string;
  /** the player page's headline numbers */
  tiles: string[];
  cols: Col[];
}

export const BATTING: Category = {
  key: "batting", label: "Batting", sort: "ops",
  tiles: ["avg", "hr", "rbi", "ops"],
  cols: [
    count("g", "G", "Games played."),
    count("pa", "PA", "Plate appearances, counted here as at bats plus walks (hit-by-pitches and sacrifices aren't in ESPN's game lines).", { wide: true }),
    count("ab", "AB", "At bats."),
    count("r", "R", "Runs scored."),
    count("h", "H", "Hits."),
    count("hr", "HR", "Home runs."),
    count("rbi", "RBI", "Runs batted in."),
    count("bb", "BB", "Walks."),
    count("k", "K", "Strikeouts.", { low: true, wide: true }),
    rate("avg", "AVG", "Batting average: hits per at bat."),
    rate("obp", "OBP", "On-base percentage: how often he reaches base (hits, walks, hit by pitch) per plate appearance."),
    rate("slg", "SLG", "Slugging percentage: total bases per at bat (a double counts 2, a home run 4)."),
    rate("ops", "OPS", "On-base plus slugging: one number for getting on and hitting for power. About .700 is average, .900 is excellent."),
  ],
};

export const PITCHING: Category = {
  key: "pitching", label: "Pitching", sort: "era",
  tiles: ["era", "k", "ip", "whip"],
  cols: [
    count("g", "G", "Games pitched."),
    count("gs", "GS", "Games started."),
    count("w", "W", "Wins."),
    count("l", "L", "Losses.", { low: true }),
    count("sv", "SV", "Saves.", { wide: true }),
    count("hld", "HLD", "Holds: a reliever who keeps a lead and hands it on.", { wide: true }),
    { key: "ip", label: "IP", tip: "Innings pitched: 172.1 is 172 innings and one out.", value: (t) => t.outs ?? 0, show: (t) => t.ip ?? "0.0" },
    count("h", "H", "Hits allowed.", { low: true, wide: true }),
    count("er", "ER", "Earned runs allowed.", { low: true, wide: true }),
    count("bb", "BB", "Walks issued.", { low: true }),
    count("k", "K", "Strikeouts."),
    count("hr", "HR", "Home runs allowed.", { low: true, wide: true }),
    { key: "era", label: "ERA", tip: "Earned run average: earned runs allowed per nine innings.", value: (t) => t.era ?? null, show: (t) => fixed(2)(t.era), min: IP_MIN, low: true },
    { key: "whip", label: "WHIP", tip: "Walks plus hits per inning pitched.", value: (t) => t.whip ?? null, show: (t) => fixed(2)(t.whip), min: IP_MIN, low: true },
    { key: "k9", label: "K/9", tip: "Strikeouts per nine innings.", value: (t) => t.k9 ?? null, show: (t) => fixed(1)(t.k9), min: IP_MIN, wide: true },
    {
      key: "value", label: "Model", low: true, wide: true,
      tip: "The model's view of a starter today: runs allowed per nine innings against an average starter (negative is better), from his strikeouts, walks and home runs and from his runs allowed, recent starts counting most. Starters only.",
      value: (t) => t.value ?? null, show: (t) => (t.value == null ? "" : signed(t.value, 2)),
    },
    {
      key: "exp_ip", label: "Exp IP", wide: true,
      tip: "Innings the model expects from him in a start, from his recent starts. Starters only.",
      value: (t) => t.exp_ip ?? null, show: (t) => (t.exp_ip == null ? "" : t.exp_ip.toFixed(1)),
    },
  ],
};

export const CATEGORIES = [BATTING, PITCHING];
export const categoryOf = (key: string | null) => (key === "pitching" ? PITCHING : BATTING);

/** Whether a row counts in the ranking on `col`: enough volume for a rate, measured against his team's games. */
export function qualifies(col: Col, p: Totals, teamGames: number): boolean {
  if (!col.min) return true;
  return (p[col.min.stat] ?? 0) >= col.min.perGame * Math.max(1, teamGames);
}

// --- people ---------------------------------------------------------------------------------

/** A name for searching: no accents, case, dots, apostrophes or hyphens ("Acuna" finds "Acuña"). */
export const foldName = (s: string) =>
  s.normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase().replace(/[.'’\-]/g, "").replace(/\s+/g, " ").trim();

const POSITIONS: Record<string, string> = {
  SP: "Starting pitcher", RP: "Relief pitcher", P: "Pitcher", C: "Catcher", "1B": "First baseman", "2B": "Second baseman",
  "3B": "Third baseman", SS: "Shortstop", LF: "Left fielder", CF: "Center fielder", RF: "Right fielder", OF: "Outfielder",
  IF: "Infielder", DH: "Designated hitter", UT: "Utility player", PH: "Pinch hitter", PR: "Pinch runner",
};
export const positionName = (pos: string | null | undefined) => (pos ? (POSITIONS[pos] ?? pos) : null);
export const isPitcher = (pos: string | null | undefined) => pos === "SP" || pos === "RP" || pos === "P";

const HEADSHOTS = "https://a.espncdn.com/combiner/i?img=/i/headshots/mlb/players/full";

export function Headshot({ id, name, size = 96, tryLoad = true }: { id: string; name: string; size?: number; tryLoad?: boolean }) {
  const [failed, setFailed] = useState(false);
  const style = { width: size, height: size };
  if (!tryLoad || failed) {
    const initials = name.split(/\s+/).filter(Boolean).map((w) => w[0]).slice(0, 2).join("");
    return <span className="headshot headshot-blank" style={{ ...style, fontSize: size * 0.36 }} aria-hidden>{initials}</span>;
  }
  return (
    <span className="headshot" style={style}>
      <img src={`${HEADSHOTS}/${id}.png&w=350&h=254`} alt="" onError={() => setFailed(true)} />
    </span>
  );
}

let pageSet: { from: string[] | undefined; ids: Set<string> } = { from: undefined, ids: new Set() };

/** Ids that have a player page on this site (built once per players.json). */
export function usePageIds(): Set<string> | null {
  const players = usePlayers();
  const ids = players.data?.page_ids;
  if (!ids) return null;
  if (pageSet.from !== ids) pageSet = { from: ids, ids: new Set(ids) };
  return pageSet.ids;
}

/** A player's name: his page here when he has one, else ESPN's. */
export function PlayerName({ id, name }: { id?: string | null; name: string | null }) {
  const pages = usePageIds();
  if (!name) return null;
  if (!id) return <>{name}</>;
  if (pages?.has(id)) return <Link to={`/player/${id}`} className="player-link">{name}</Link>;
  return (
    <a href={`https://www.espn.com/mlb/player/_/id/${id}`} target="_blank" rel="noopener noreferrer" className="player-link" title={`${name} on ESPN`}>
      {name}
    </a>
  );
}

// --- the stat table ---------------------------------------------------------------------------

/** One category's table: the Players page (ranked, with team logos) and a team page (its own players). */
export function StatTable({ rows, cat, sort, asc, onSort, rank, teamGames, showTeam = true, cols }: {
  rows: PlayerRow[];
  cat: Category;
  sort: string;
  asc: boolean;
  onSort: (key: string) => void;
  /** number the rows (only those that qualify on the sorted column) */
  rank?: boolean;
  teamGames: (p: PlayerRow) => number;
  showTeam?: boolean;
  /** the columns to show, when not all of the category's */
  cols?: Col[];
}) {
  const shownCols = cols ?? cat.cols;
  const col = cat.cols.find((c) => c.key === sort);
  const arrow = (key: string) => (key === sort ? <span className="sort-arrow" aria-hidden>{asc ? "▲" : "▼"}</span> : null);
  const ariaSort = (key: string) => (key === sort ? (asc ? "ascending" : "descending") : undefined);
  return (
    <div className="scroll-x">
      <table className="table compact players-table">
        <thead>
          <tr>
            {rank && <th className="num sticky-1"><ColTip label="#" tip="Place in the current sort." /></th>}
            <th className={rank ? "sticky-2" : "sticky-0"} aria-sort={ariaSort("name")}>
              <ColTip label={<>Player{arrow("name")}</>} tip="Sort by name." onClick={() => onSort("name")} />
            </th>
            <th className="wide-only"><ColTip label="Pos" tip="Position (from his team's roster; blank when he's on none)." /></th>
            {shownCols.map((c) => (
              <th key={c.key} className={`num${c.wide ? " wide-only" : ""}`} aria-sort={ariaSort(c.key)}>
                <ColTip label={<>{arrow(c.key)}{c.label}</>} tip={c.tip} onClick={() => onSort(c.key)} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((p, i) => {
            const ok = !col || qualifies(col, p, teamGames(p));
            return (
              <tr key={p.id}>
                {rank && <td className="num muted sticky-1">{ok ? i + 1 : ""}</td>}
                <td className={rank ? "sticky-2" : "sticky-0"}>
                  <span className="player-cell">
                    {showTeam && (p.team ? <TeamMark abbr={p.team} label="none" size={20} /> : <span className="logo-gap" />)}
                    {(p.teams?.length ?? 0) > 1 && <span className="muted small traded" title={`Played for ${p.teams!.join(", ")}`}>{p.teams!.length} teams</span>}
                    <PlayerName id={p.id} name={p.name} />
                    {p.status && <span className="wide-only"><StatusPill status={p.status} /></span>}
                  </span>
                </td>
                <td className="wide-only muted" title={positionName(p.pos) ?? undefined}>{p.pos ?? ""}</td>
                {shownCols.map((c) => (
                  <td key={c.key} className={`num${c.key === sort ? " sorted" : ""}${c.wide ? " wide-only" : ""}${c.min && !qualifies(c, p, teamGames(p)) ? " muted" : ""}`}>
                    {c.show(p)}
                  </td>
                ))}
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Sort rows on a column: those that qualify first (on rates), then the rest; ties by the category's main stat. */
export function sortRows(rows: PlayerRow[], cat: Category, sort: string, asc: boolean, teamGames: (p: PlayerRow) => number): PlayerRow[] {
  const col = cat.cols.find((c) => c.key === sort);
  const main = cat.key === "batting" ? cat.cols.find((c) => c.key === "pa")! : cat.cols.find((c) => c.key === "ip")!;
  return [...rows].sort((a, b) => {
    if (sort === "name" || !col) return (a.name ?? "").localeCompare(b.name ?? "") * (asc ? 1 : -1);
    const qa = qualifies(col, a, teamGames(a)), qb = qualifies(col, b, teamGames(b));
    if (qa !== qb) return qa ? -1 : 1;
    const va = col.value(a), vb = col.value(b);
    if (va === null) return vb === null ? 0 : 1;
    if (vb === null) return -1;
    return (asc ? va - vb : vb - va) || (main.value(b) ?? 0) - (main.value(a) ?? 0);
  });
}

/** Which way a column sorts on the first click: low to high for ERA, WHIP, strikeouts at the plate and names. */
export function firstAsc(cat: Category, key: string): boolean {
  return key === "name" || !!cat.cols.find((c) => c.key === key)?.low;
}
