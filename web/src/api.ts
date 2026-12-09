// Shapes of the JSON files written by src/mlb_predictor/export/site.py (and export/players.py), and their loaders.
// Runs are kept in the `home_pts`/`away_pts` fields: the name the three forecasters and the hub share.
import { useQuery } from "@tanstack/react-query";

export interface TeamInfo {
  id: string;
  abbr: string;
  name: string;
  short: string;
  location?: string;
  color: string | null;
  alt_color: string | null;
  /** "AL" or "NL" */
  league: string;
  /** "East", "Central" or "West" */
  division: string;
}

export interface ForecastNumbers {
  p_home: number;
  /** predicted runs */
  home_pts: number;
  away_pts: number;
  margin: number;
  total: number;
  source?: string;
}

/** A starting pitcher as the scoreboard lists him (the probable, or the actual starter once the box score is in). */
export interface StarterName {
  id: string | null;
  name: string | null;
}

export interface GameSummary {
  id: string;
  date: string;
  /** first pitch, UTC ISO */
  tip: string | null;
  /** false: ESPN hasn't set the time yet (the time shown is a placeholder) */
  time_valid?: boolean;
  state: "pre" | "in" | "post";
  detail: string | null;
  /** 1 spring training, 2 regular season, 3 postseason */
  type?: number;
  /** "Doubleheader - Game 2", "ALDS - Game 3", "Spring training", "MLB World Tour: Tokyo Series" */
  label?: string | null;
  home: string;
  away: string;
  /** runs */
  home_pts: number | null;
  away_pts: number | null;
  /** innings played (10 = one extra inning) */
  innings?: number | null;
  /** postponed, suspended or cancelled: no score, never graded */
  postponed?: boolean;
  neutral: boolean;
  venue?: string | null;
  starters?: { home: StarterName | null; away: StarterName | null };
  lock: "early" | "final" | null;
  /** games/{id}.json exists */
  has_page?: boolean;
  forecast?: ForecastNumbers;
  grade?: { correct: boolean | null; basis: string; rehearsal?: boolean; margin_error?: number; total_error?: number };
}

export interface Step {
  label: string;
  /** runs of home margin this step adds */
  margin: number;
  /** runs of total this step adds */
  total: number;
}

/** A starting pitcher in a forecast: the model's view of him against his team's usual rotation. */
export interface StarterForecast {
  id: string | null;
  name: string | null;
  throws: string | null;
  /** false: no probable listed yet, so the forecast assumes the team's usual rotation */
  known: boolean;
  /** runs allowed per nine innings compared with an average starter (negative = better) */
  value: number | null;
  /** the same for the team's usual rotation */
  rotation: number;
  /** innings he is expected to pitch */
  exp_ip: number;
  starts: number;
  /** runs he adds to what his team allows tonight, against the usual rotation (negative = fewer) */
  runs: number;
}

export interface TeamForecast {
  team_id: string;
  /** runs scored per game above an average team, in a neutral park */
  off: number;
  /** runs kept off the board per game, compared with an average team (higher is better) */
  def: number;
  net: number;
  record: string;
}

export interface Forecast extends ForecastNumbers {
  game_id: string;
  tip_utc: string;
  /** the park's run factor (1.10 = 10% more runs than an average park) */
  park: number;
  steps: Step[];
  starters: { home: StarterForecast; away: StarterForecast };
  teams: { home: TeamForecast; away: TeamForecast };
  model_version: string;
}

export interface Benchmarks {
  /** ESPN's projection: the home team's chance to win */
  espn_home: number | null;
  /** the betting market's chance for the home team, without the bookmaker's margin */
  market_p_home: number | null;
  market_total: number | null;
  market_provider: string | null;
  ml_home: number | null;
  ml_away: number | null;
}

export interface Lock extends ForecastNumbers {
  game_id: string;
  basis: "early" | "final";
  locked_at: string;
  tip_utc: string;
  steps: Step[];
  starters?: { home: Partial<StarterForecast>; away: Partial<StarterForecast> };
  benchmarks: Benchmarks;
  model_version: string;
}

export interface Injury {
  /** ESPN athlete id */
  id?: string | null;
  name: string | null;
  pos?: string | null;
  /** "Out", "Day-To-Day", "10-Day-IL", "60-Day-IL", "Suspension" */
  status: string | null;
  injury: string | null;
  return_date: string | null;
  comment: string | null;
  updated: string | null;
}

/** What the model said walking forward through history, for games before the site went live. */
export interface BacktestForecast extends ForecastNumbers {
  park: number | null;
  starter_runs: { home: number | null; away: number | null };
  records: { home: string; away: string };
  market_p_home: number | null;
  espn_home: number | null;
}

export interface GameDetail extends GameSummary {
  venue_city?: string | null;
  /** doubleheader game number (1 or 2) */
  dh?: number | null;
  /** season record as of the latest export ("88-74") */
  records?: { home: string; away: string };
  current: Forecast | null;
  locks: { early?: Lock; final?: Lock };
  teams: { home: TeamInfo; away: TeamInfo };
  injuries: { home: Injury[]; away: Injury[] };
  backtest?: BacktestForecast;
}

export interface DaysIndex {
  season: number;
  today: string;
  days: { date: string; games: number | null; types?: number[]; season?: number }[];
}

export interface RatingRow {
  rank: number;
  abbr: string;
  name: string;
  net: number;
  off: number;
  def: number;
  record: string;
  win_share: number | null;
  league: string;
  division: string;
  /** the home park's run factor */
  park: number | null;
  venue: string | null;
}

export interface RosterRow {
  id: string;
  name: string;
  pos: string | null;
  jersey: string | null;
  /** Pitchers, Catchers, Infielders, Outfielders, Designated Hitter */
  unit: string | null;
  throws: string | null;
  bats: string | null;
  age: number | null;
  height: string | null;
  weight: string | null;
  experience: number | null;
  status: string | null;
  injury: string | null;
}

/** A pitcher who started in the season shown: his line and the model's current value. */
export interface StarterRow {
  id: string;
  name: string;
  team: string;
  throws: string | null;
  gs: number;
  g: number;
  /** innings as baseball writes them: "172.1" is 172 and a third */
  ip: string;
  era: number | null;
  k9: number | null;
  bb9: number | null;
  hr9: number | null;
  ip_per_start: number | null;
  /** runs allowed per nine innings compared with an average starter, on the model's scale (negative = better) */
  value: number;
  v_fip: number;
  v_ra: number;
  exp_ip: number;
  last_start: string | null;
}

export interface TeamFile {
  team: TeamInfo;
  rank: number;
  rating: RatingRow;
  park: { venue_id: string; venue: string | null; factor: number } | null;
  history: { date: string; net: number }[];
  rotation: StarterRow[];
  roster: RosterRow[];
  injuries: Injury[];
  schedule: GameSummary[];
}

export interface StandingRow {
  abbr: string;
  name: string;
  wins: string;
  losses: string;
  pct: string | null;
  /** games behind the division leader */
  gb: string | null;
  seed: string | null;
  streak: string | null;
  home: string | null;
  road: string | null;
  last10: string | null;
  /** runs for and against */
  rf: string | null;
  ra: string | null;
  diff: string | null;
  clincher?: string | null;
  /** record in extra-inning games */
  extra?: string | null;
  /** last ten results, oldest first */
  form?: FormGame[];
  next?: NextGame | null;
  /** how far the team went in the postseason ("Won World Series", "Lost Division Series"); absent = missed it */
  postseason?: string;
}

export interface Division {
  name: string;
  /** "East", "Central", "West" */
  short: string;
  teams: StandingRow[];
}

export interface WildCardRow {
  abbr: string;
  /** games behind the last wild-card spot (negative: ahead of the first team out) */
  wc_gb: number | null;
  /** holds a wild-card spot */
  in: boolean;
}

export interface League {
  name: string;
  abbr?: string;
  divisions: Division[];
  wild_card: WildCardRow[];
}

export interface Standings {
  season: number;
  leagues: League[];
}

export interface FormGame {
  id: string;
  date: string;
  opp: string;
  home: boolean;
  result: "W" | "L" | "T";
  /** this team's runs first: "5-3" */
  score: string;
  has_page: boolean;
}

export interface NextGame {
  id: string;
  date: string;
  tip: string | null;
  state: "pre" | "in" | "post";
  opp: string;
  home: boolean;
  /** this team's chance to win, from the latest forecast or lock */
  p_win: number | null;
  spring?: boolean;
  has_page: boolean;
}

export interface Metrics {
  n: number;
  accuracy: number | null;
  brier?: number | null;
  log_loss?: number | null;
  margin_mae?: number;
  total_mae?: number;
}

export interface CalibrationBin {
  lo: number;
  hi: number;
  n: number;
  predicted: number;
  actual: number;
}

export interface TrackSummary {
  n: number;
  /** locked games that were postponed (not graded) */
  void?: number;
  final_locks?: number;
  missed_final_locks?: number;
  /** games whose starting pitcher wasn't the one the lock expected */
  starter_changed?: number;
  model?: Metrics;
  always_home?: Metrics;
  head_to_head?: Record<string, { benchmark: Metrics; model: Metrics }>;
  calibration?: CalibrationBin[];
  weekly?: { week: string; n: number; accuracy: number; brier: number }[];
}

export interface GradedGame {
  game_id: string;
  date: string;
  basis: string;
  locked_at: string;
  home: string;
  away: string;
  p_home: number;
  pred_home_pts: number;
  pred_away_pts: number;
  home_pts: number;
  away_pts: number;
  correct: boolean | null;
  /** "home", "away" or "home,away": the starter wasn't the one locked */
  starter_changed?: string | null;
  espn_home: number | null;
  market_p_home: number | null;
}

export interface TrackRecord {
  summary: TrackSummary;
  games: GradedGame[];
  /** spring-training locks: a rehearsal of the machinery, never counted */
  rehearsal?: { summary: TrackSummary; games: GradedGame[]; locked: number };
}

export interface BacktestSummary {
  holdout_season: string;
  tune_seasons: string[];
  games: number;
  variants: Record<string, Partial<Metrics> & { label?: string }>;
  better_record_accuracy?: number;
  comparisons: Record<string, { mean_diff: number; lo: number; hi: number; n?: number }>;
  starter?: { k_fip: number; k_ra: number; k_fip_ci: number[]; k_ra_ci: number[] };
  sigma?: number;
  total_offset?: number;
  calibration?: CalibrationBin[];
  caveat: string;
}

export interface Meta {
  season: number;
  season_label: string;
  today: string;
  /** "spring", "regular", "postseason", "preseason" (Opening Day within 45 days) or "offseason" */
  phase: string;
  next_regular: string | null;
  next_spring: string | null;
  model_version: string;
  sigma: number;
  total_offset: number;
  half_life_days: number | null;
  pitcher_half_life_days: number | null;
  park_half_life_days: number | null;
  season_carry: number;
  k_fip: number;
  k_ra: number;
  home_field: number;
  league_runs: number;
  lock_windows: { early_hours: number; final_start_min: number; final_end_min: number };
  ratings_as_of: string | null;
  backtest: BacktestSummary | null;
  teams: TeamInfo[];
  generated_at: string;
  content_hash: string;
}

const DATA = `${import.meta.env.BASE_URL}data/`;

export class NotFound extends Error {}

export async function fetchData<T>(path: string): Promise<T> {
  const res = await fetch(DATA + path, { cache: "no-cache" });
  if (res.status === 404) throw new NotFound(path);
  if (!res.ok) throw new Error(`${path}: HTTP ${res.status}`);
  // GitHub Pages answers a missing file with 404; dev servers answer with the app page instead
  if ((res.headers.get("content-type") ?? "").includes("text/html")) throw new NotFound(path);
  return (await res.json()) as T;
}

const FIVE_MIN = 5 * 60 * 1000;

function useData<T>(path: string | null) {
  return useQuery({
    queryKey: ["data", path],
    queryFn: () => fetchData<T>(path as string),
    enabled: path !== null,
    staleTime: FIVE_MIN,
    retry: (count, err) => !(err instanceof NotFound) && count < 2,
  });
}

export const useMeta = () => useData<Meta>("meta.json");
export const useDaysIndex = () => useData<DaysIndex>("days/index.json");
export const useDay = (date: string | null) => useData<{ date: string; games: GameSummary[] }>(date ? `days/${date}.json` : null);
export const useGame = (id: string) => useData<GameDetail>(`games/${id}.json`);
export const useTeam = (abbr: string) => useData<TeamFile>(`teams/${abbr}.json`);
export const useRatings = () =>
  useData<{ as_of: string | null; season: number; home_field: number; league_runs: number; teams: RatingRow[] }>("ratings.json");
export const useStarters = () => useData<{ season: number; as_of: string | null; pitchers: StarterRow[] }>("starters.json");
export const useStandings = () => useData<Standings>("standings.json");
export const useTrackRecord = () => useData<TrackRecord>("track-record.json");

export interface SeasonInfo {
  /** a season is one calendar year: spring training in February, the World Series by early November */
  season: number;
  label: string;
  /** first and last game dates on file */
  first: string;
  last: string;
}

/** A finished season's game: regular season (type 2) or postseason (3). */
export interface PastGame {
  id: string;
  date: string;
  tip?: string | null;
  type: number;
  label?: string | null;
  away: string;
  home: string;
  away_pts: number | null;
  home_pts: number | null;
  /** innings played, and innings scheduled (7 for the 2020-21 doubleheaders) */
  innings: number | null;
  sched: number | null;
}

export const useSeasons = () => useData<{ current: number; seasons: SeasonInfo[] }>("seasons/index.json");
export const usePastGames = (season: number | null) => useData<{ season: number; games: PastGame[] }>(season ? `seasons/${season}/games.json` : null);
export const usePastStandings = (season: number | null) => useData<Standings>(season ? `seasons/${season}/standings.json` : null);

// --- players (export/players.py) ---------------------------------------------------------

/** A batter's numbers over a season (or one game, in a log line); a count that is zero is left out. */
export interface BattingTotals {
  g?: number;
  /** at bats plus walks: the plate appearances the qualifying minimum counts */
  pa?: number;
  ab?: number;
  r?: number;
  h?: number;
  hr?: number;
  rbi?: number;
  bb?: number;
  k?: number;
  /** ESPN's season figures (regular season) */
  avg?: number;
  obp?: number;
  slg?: number;
  ops?: number;
}

export interface PitchingTotals {
  g?: number;
  gs?: number;
  outs?: number;
  /** "172.1" */
  ip?: string;
  h?: number;
  r?: number;
  er?: number;
  bb?: number;
  k?: number;
  hr?: number;
  w?: number;
  l?: number;
  sv?: number;
  hld?: number;
  bs?: number;
  era?: number;
  whip?: number;
  k9?: number;
  bb9?: number;
}

interface PlayerBase {
  id: string;
  name: string | null;
  /** current team (this season), else the last team he played for that season */
  team: string | null;
  /** every team he played for that season, in order, when more than one */
  teams?: string[];
  pos: string | null;
  throws?: string;
  /** today's injury report (this season's list only) */
  status?: string;
}

export type BatterRow = PlayerBase & BattingTotals;
export type PitcherRow = PlayerBase & PitchingTotals & { value?: number; exp_ip?: number };

export interface PlayersFile {
  season: number;
  season_label: string;
  /** regular-season games each team has finished: the base of the qualifying minimums */
  team_games: Record<string, number>;
  batters: BatterRow[];
  pitchers: PitcherRow[];
  post_batters: BatterRow[];
  post_pitchers: PitcherRow[];
  /** this season's file only: every player with a page */
  page_ids?: string[];
}

export interface SeasonBatting extends BattingTotals {
  season: number;
  label: string;
  /** 2 regular season, 3 postseason */
  type: number;
  teams: string[];
}

export interface SeasonPitching extends PitchingTotals {
  season: number;
  label: string;
  type: number;
  teams: string[];
}

export interface LogLine {
  /** game id */
  id: string;
  date: string;
  type: number;
  team: string;
  opp: string;
  home: boolean;
  result: "W" | "L" | null;
  score: string | null;
  bat?: BattingTotals & { pos?: string };
  pit?: { gs?: number; ip?: string; h?: number; r?: number; er?: number; bb?: number; k?: number; hr?: number; pc?: number; dec?: string };
}

export interface PlayerFile {
  id: string;
  name: string;
  pos: string | null;
  team: string | null;
  on_roster: boolean;
  jersey: string | null;
  bats: string | null;
  throws: string | null;
  age: number | null;
  height: string | null;
  weight: string | null;
  experience: number | null;
  headshot: boolean;
  injury: { status: string | null; injury: string | null; return_date: string | null; comment: string | null } | null;
  /** the model's view of a pitcher: value (runs per nine vs average, negative = better) and expected innings */
  model: { value: number; v_fip: number; v_ra: number; exp_ip: number; starts: number } | null;
  season: number;
  season_label: string;
  batting: SeasonBatting[];
  pitching: SeasonPitching[];
  /** this season's games, newest first */
  log: LogLine[];
}

export const usePlayers = () => useData<PlayersFile>("players.json");
export const usePastPlayers = (season: number | null) => useData<PlayersFile>(season ? `seasons/${season}/players.json` : null);
export const usePlayer = (id: string) => useData<PlayerFile>(`players/${id}.json`);
