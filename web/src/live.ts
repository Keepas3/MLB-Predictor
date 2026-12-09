// Live scores straight from ESPN's public scoreboard (it allows cross-origin reads).
// The exported JSON is refreshed only by the pipeline; this layer keeps scores current.
import { useQuery } from "@tanstack/react-query";
import type { GameSummary } from "./api";

export const ESPN = "https://site.api.espn.com/apis/site/v2/sports/baseball/mlb";

/** Where a live game stands: the count, the outs and who is on base. */
export interface Situation {
  balls: number;
  strikes: number;
  outs: number;
  onFirst: boolean;
  onSecond: boolean;
  onThird: boolean;
  batter: string | null;
  pitcher: string | null;
}

export interface LiveGame {
  id: string;
  state: "pre" | "in" | "post";
  /** "Top 5th", "Bot 9th", "Final", "Final/10", "Delayed" */
  detail: string;
  homeScore: number | null;
  awayScore: number | null;
  postponed: boolean;
  /** the inning */
  period: number;
  home: string;
  away: string;
  situation: Situation | null;
}

interface EspnCompetitor {
  homeAway: string;
  score?: string;
  team?: { abbreviation?: string };
}

interface EspnAthleteRef {
  athlete?: { displayName?: string; shortName?: string };
}

interface EspnSituation {
  balls?: number;
  strikes?: number;
  outs?: number;
  onFirst?: boolean;
  onSecond?: boolean;
  onThird?: boolean;
  batter?: EspnAthleteRef;
  pitcher?: EspnAthleteRef;
}

interface EspnStatus {
  period?: number;
  type?: { name?: string; state?: string; completed?: boolean; shortDetail?: string; detail?: string };
}

interface EspnEvent {
  id: string;
  status?: EspnStatus;
  competitions?: { competitors?: EspnCompetitor[]; status?: EspnStatus; situation?: EspnSituation }[];
}

/** Called off: ESPN marks these final-but-not-completed, or by name (postponed, suspended, cancelled). */
function isCalledOff(status: EspnStatus): boolean {
  const name = (status.type?.name ?? "").toUpperCase();
  return (status.type?.state === "post" && status.type?.completed === false)
    || name.includes("POSTPONED") || name.includes("CANCELED") || name.includes("SUSPENDED");
}

export function parseSituation(s: EspnSituation | undefined): Situation | null {
  if (!s) return null;
  const who = (r?: EspnAthleteRef) => r?.athlete?.shortName ?? r?.athlete?.displayName ?? null;
  return {
    balls: s.balls ?? 0,
    strikes: s.strikes ?? 0,
    outs: s.outs ?? 0,
    onFirst: !!s.onFirst,
    onSecond: !!s.onSecond,
    onThird: !!s.onThird,
    batter: who(s.batter),
    pitcher: who(s.pitcher),
  };
}

export function parseScoreboard(data: { events?: EspnEvent[] }): Map<string, LiveGame> {
  const out = new Map<string, LiveGame>();
  for (const e of data.events ?? []) {
    const comp = e.competitions?.[0];
    const status = comp?.status ?? e.status ?? {};
    const state = (status.type?.state ?? "pre") as LiveGame["state"];
    const home = comp?.competitors?.find((c) => c.homeAway === "home");
    const away = comp?.competitors?.find((c) => c.homeAway === "away");
    const postponed = isCalledOff(status); // ESPN shows 0-0 for these
    const score = (c?: EspnCompetitor) => (state === "pre" || postponed || c?.score === undefined ? null : Number(c.score));
    out.set(e.id, {
      id: e.id,
      state: postponed && state === "in" ? "post" : state,
      detail: status.type?.shortDetail ?? status.type?.detail ?? "",
      homeScore: score(home),
      awayScore: score(away),
      postponed,
      period: status.period ?? 0,
      home: home?.team?.abbreviation ?? "",
      away: away?.team?.abbreviation ?? "",
      situation: state === "in" ? parseSituation(comp?.situation) : null,
    });
  }
  return out;
}

/** How often to poll: fast while anything is live, slower when a first pitch is near, otherwise not at all. */
export function pollInterval(games: Pick<GameSummary, "id" | "tip" | "state">[], live: Map<string, LiveGame> | undefined, now: number): number | false {
  let soon = false;
  for (const g of games) {
    const state = live?.get(g.id)?.state ?? g.state;
    if (state === "in") return 15_000;
    if (state === "pre" && g.tip) {
      const minutes = (Date.parse(g.tip) - now) / 60_000;
      // includes first pitches already passed but not yet shown as started (rain delays), up to a few hours late
      if (minutes < 30 && minutes > -240) soon = true;
    }
  }
  return soon ? 60_000 : false;
}

/** Merge a live entry over an exported game summary. */
export function mergeLive<T extends GameSummary>(g: T, live?: LiveGame): T {
  if (!live) return g;
  return {
    ...g,
    state: live.state,
    detail: live.detail || g.detail,
    postponed: live.postponed || g.postponed,
    home_pts: live.postponed ? null : (live.homeScore ?? g.home_pts),
    away_pts: live.postponed ? null : (live.awayScore ?? g.away_pts),
  };
}

/** Live scores for the games of some ET dates (one ESPN request per date). */
export function useLiveScoreboard(dates: string | string[] | null, games: Pick<GameSummary, "id" | "tip" | "state">[] | undefined) {
  const list = dates === null ? [] : Array.isArray(dates) ? dates : [dates];
  return useQuery({
    queryKey: ["espn-scoreboard", list.join(",")],
    enabled: list.length > 0 && !!games && games.length > 0 && games.some((g) => g.state !== "post"),
    queryFn: async () => {
      const out = new Map<string, LiveGame>();
      for (const date of list) {
        const res = await fetch(`${ESPN}/scoreboard?dates=${date.replaceAll("-", "")}`);
        if (!res.ok) throw new Error(`ESPN ${res.status}`);
        for (const [id, g] of parseScoreboard(await res.json())) out.set(id, g);
      }
      return out;
    },
    refetchInterval: (q) => pollInterval(games ?? [], q.state.data, Date.now()),
    refetchIntervalInBackground: false, // hidden tabs stop polling
    retry: 1,
    staleTime: 10_000,
  });
}

// --- game page: box score from ESPN's summary ---------------------------------------

/** One player's line in a box-score table. */
export interface BoxLine {
  id?: string;
  name: string;
  /** "RF", "SP" */
  pos: string;
  /** batting: false for a substitute (indented under the starter he replaced) */
  starter: boolean;
  /** batting order slot, 1 to 9 (0 for pitchers) */
  order: number;
  /** pitching: "W, 4-2", "S, 31", "H, 12" */
  note: string | null;
  /** ESPN's labels -> values ("H-AB" -> "2-4") */
  stats: Record<string, string>;
}

export interface BoxGroup {
  /** "batting" or "pitching" */
  name: string;
  labels: string[];
  players: BoxLine[];
  totals: string[] | null;
}

/** The home team's chance to win after one play. `t`: the play's place in the game, in half-innings. */
export interface WinPoint {
  t: number;
  home: number;
  /** "Top 5th" */
  label: string;
}

export interface TeamBox {
  abbr: string;
  /** team totals by ESPN name ("hits", "homeRuns") */
  stats: Record<string, string>;
  batting: BoxGroup | null;
  pitching: BoxGroup | null;
}

export interface ScoringPlay {
  inning: number;
  /** "Top" or "Bottom" */
  half: string;
  team: string;
  text: string;
  away: number;
  home: number;
}

export interface LineScore {
  /** runs by inning; null for an inning not batted (the home team that didn't need the bottom of the 9th) */
  runs: (number | null)[];
  r: number | null;
  h: number | null;
  e: number | null;
}

export interface LiveBox {
  state: LiveGame["state"];
  detail: string;
  linescore: { home: LineScore; away: LineScore };
  /** innings so far, at least 9 */
  innings: number;
  winProb: WinPoint[];
  scoring: ScoringPlay[];
  /** "W: Misiorowski (2-0)", "L: Rasmussen (2-1)", "S: ..." once the game is over */
  decisions: { role: string; name: string; record: string | null }[];
  teams: { home: TeamBox; away: TeamBox };
}

interface EspnPlay {
  id?: string;
  period?: { type?: string; number?: number };
  text?: string;
  scoringPlay?: boolean;
  awayScore?: number;
  homeScore?: number;
  team?: { id?: string };
}

interface SummaryCompetitor {
  id: string;
  homeAway: string;
  score?: string;
  hits?: number;
  errors?: number;
  linescores?: { displayValue?: string; value?: number }[];
  team?: { abbreviation?: string };
}

interface SummaryJson {
  header?: {
    competitions?: {
      status?: EspnStatus & {
        featuredAthletes?: { name?: string; displayName?: string; athlete?: { displayName?: string; shortName?: string; record?: string; saves?: string } }[];
      };
      competitors?: SummaryCompetitor[];
    }[];
  };
  winprobability?: { homeWinPercentage?: number; playId?: string }[];
  plays?: EspnPlay[];
  boxscore?: {
    teams?: { team?: { id?: string; abbreviation?: string }; statistics?: { name?: string; stats?: { name: string; displayValue: string }[] }[] }[];
    players?: {
      team?: { id?: string };
      statistics?: {
        type?: string;
        name?: string;
        labels?: string[];
        totals?: string[];
        athletes?: {
          athlete?: { id?: string; displayName?: string; shortName?: string; position?: { abbreviation?: string } };
          position?: string | { abbreviation?: string };
          starter?: boolean;
          batOrder?: number;
          notes?: { type?: string; text?: string }[];
          stats?: string[];
        }[];
      }[];
    }[];
  };
}

/** "5th" */
export function ordinal(n: number): string {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return `${n}${s[(v - 20) % 10] ?? s[v] ?? s[0]}`;
}

/** A play's place in the game in half-innings: the top of the 1st is 0, the bottom of the 1st 1, the top of the 2nd 2. */
export function halfInning(type: string | undefined, inning: number): number {
  return (inning - 1) * 2 + ((type ?? "").toLowerCase().startsWith("bot") ? 1 : 0);
}

export function parseSummary(data: SummaryJson): LiveBox | null {
  const comp = data.header?.competitions?.[0];
  if (!comp) return null;
  const side = (ha: string) => comp.competitors?.find((c) => c.homeAway === ha);
  const home = side("home"), away = side("away");
  const line = (c?: SummaryCompetitor): LineScore => ({
    runs: (c?.linescores ?? []).map((l) => {
      const v = l.displayValue ?? (l.value !== undefined ? String(l.value) : "");
      return v === "" || v === "X" || v === "-" ? null : Number(v);
    }),
    r: c?.score !== undefined ? Number(c.score) : null,
    h: c?.hits ?? null,
    e: c?.errors ?? null,
  });
  const teamBlock = (id?: string, fallback = ""): TeamBox => {
    const t = data.boxscore?.teams?.find((x) => x.team?.id === id);
    const stats: Record<string, string> = {};
    for (const group of t?.statistics ?? []) {
      for (const s of group.stats ?? []) if (!(`${group.name}.${s.name}` in stats)) stats[`${group.name}.${s.name}`] = s.displayValue;
    }
    const groups = data.boxscore?.players?.find((x) => x.team?.id === id)?.statistics ?? [];
    const group = (kind: string): BoxGroup | null => {
      const g = groups.find((x) => (x.type ?? x.name ?? "").toLowerCase() === kind);
      if (!g) return null;
      const labels = g.labels ?? [];
      return {
        name: kind,
        labels,
        totals: g.totals ?? null,
        players: (g.athletes ?? []).map((a) => ({
          id: a.athlete?.id,
          name: a.athlete?.displayName ?? "",
          // batters: the position played in this game ("LF"); pitchers: starter or reliever ("SP", "RP")
          pos: (kind === "pitching" ? a.athlete?.position?.abbreviation : undefined)
            ?? (typeof a.position === "string" ? a.position : a.position?.abbreviation) ?? a.athlete?.position?.abbreviation ?? "",
          starter: a.starter !== false,
          order: a.batOrder ?? 0,
          note: a.notes?.find((n) => n.type === "pitchingDecision")?.text ?? null,
          stats: Object.fromEntries(labels.map((l, i) => [l, a.stats?.[i] ?? ""])),
        })),
      };
    };
    return { abbr: t?.team?.abbreviation ?? fallback, stats, batting: group("batting"), pitching: group("pitching") };
  };
  // ESPN's win chance comes with a play id; the play says which half-inning it was
  const plays = new Map<string | undefined, EspnPlay>();
  for (const p of data.plays ?? []) plays.set(p.id, p);
  let innings = 9;
  const winProb: WinPoint[] = [];
  (data.winprobability ?? []).forEach((w, i) => {
    const play = plays.get(w.playId);
    const inning = play?.period?.number;
    if (typeof w.homeWinPercentage !== "number" || !play || !inning) return;
    innings = Math.max(innings, inning);
    // several points in one half-inning are spread across it, in order
    winProb.push({ t: halfInning(play.period?.type, inning) + 0.001 * i, home: w.homeWinPercentage, label: `${(play.period?.type ?? "").startsWith("Bot") ? "Bot" : "Top"} ${ordinal(inning)}` });
  });
  winProb.sort((a, b) => a.t - b.t);
  // the batting team scores: the visitors in the top of an inning, the home team in the bottom
  const scorer = (type?: string) => ((type ?? "").toLowerCase().startsWith("bot") ? home : away)?.team?.abbreviation ?? "";
  const scoring: ScoringPlay[] = (data.plays ?? []).filter((p) => p.scoringPlay).map((p) => ({
    inning: p.period?.number ?? 0,
    half: p.period?.type ?? "",
    team: scorer(p.period?.type),
    text: p.text ?? "",
    away: p.awayScore ?? 0,
    home: p.homeScore ?? 0,
  }));
  const decisions = (comp.status?.featuredAthletes ?? []).flatMap((f) => {
    const role = f.name === "winningPitcher" ? "W" : f.name === "losingPitcher" ? "L" : f.name === "savingPitcher" ? "S" : null;
    if (!role || !f.athlete?.displayName) return [];
    const record = role === "S" ? (f.athlete.saves ? `${f.athlete.saves}` : null) : (f.athlete.record ?? null);
    return [{ role, name: f.athlete.displayName, record }];
  });
  const hl = line(home), al = line(away);
  innings = Math.max(innings, hl.runs.length, al.runs.length);
  return {
    state: (comp.status?.type?.state ?? "pre") as LiveGame["state"],
    detail: comp.status?.type?.shortDetail ?? comp.status?.type?.detail ?? "",
    linescore: { home: hl, away: al },
    innings,
    winProb,
    scoring,
    decisions,
    teams: { home: teamBlock(home?.id, home?.team?.abbreviation), away: teamBlock(away?.id, away?.team?.abbreviation) },
  };
}

export function useLiveBox(gameId: string, enabled: boolean) {
  return useQuery({
    queryKey: ["espn-summary", gameId],
    enabled,
    queryFn: async () => {
      const res = await fetch(`${ESPN}/summary?event=${gameId}`);
      if (!res.ok) throw new Error(`ESPN ${res.status}`);
      return parseSummary(await res.json());
    },
    refetchInterval: (q) => (q.state.data?.state === "in" ? 30_000 : false),
    refetchIntervalInBackground: false,
    retry: 1,
  });
}
