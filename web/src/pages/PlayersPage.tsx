import { useMemo } from "react";
import { Link, useSearchParams } from "react-router";
import { usePastPlayers, usePlayers } from "../api";
import { asLeague, Failed, LeagueSwitch, Loading, useTeams } from "../components/bits";
import { CATEGORIES, categoryOf, firstAsc, foldName, sortRows, StatTable, type PlayerRow } from "../components/players";
import { SeasonSelect, useSeasonParam } from "../components/seasons";

const PAGE = 50;

/** A pitcher who started at least half the games he pitched. */
const isStarter = (p: PlayerRow) => (p.gs ?? 0) * 2 >= (p.g ?? 0) && (p.gs ?? 0) > 0;

export function PlayersPage() {
  const { past, current, seasons, setSeason } = useSeasonParam();
  const [params, setParams] = useSearchParams();
  const now = usePlayers();
  const old = usePastPlayers(past ? past.season : null);
  const file = past ? old : now;
  const teams = useTeams();
  const cat = categoryOf(params.get("cat"));
  const hasPost = (file.data?.post_batters.length ?? 0) + (file.data?.post_pitchers.length ?? 0) > 0;
  const post = params.get("phase") === "post" && hasPost;
  const q = params.get("q") ?? "";
  const team = params.get("team") ?? "";
  const league = asLeague(params.get("league"));
  const role = params.get("role") ?? "";
  const sort = params.get("sort") ?? cat.sort;
  const dir = params.get("dir");
  const asc = dir ? dir === "asc" : firstAsc(cat, sort);
  const all = params.get("all") === "1";

  const set = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    for (const [k, v] of Object.entries(changes)) {
      if (v === null || v === "") next.delete(k);
      else next.set(k, v);
    }
    setParams(next, { replace: true });
  };
  const sortBy = (key: string) => {
    if (key === sort) set({ dir: asc ? "desc" : "asc" });
    else set({ sort: key === cat.sort ? null : key, dir: null });
  };

  // rate minimums: in the regular season, per game his team has played; in the postseason, per game he played
  const teamGames = useMemo(() => {
    const tg = file.data?.team_games ?? {};
    return (p: PlayerRow) => (post ? (p.g ?? 0) : (p.team && tg[p.team]) || (p.g ?? 0));
  }, [file.data, post]);

  const rows = useMemo(() => {
    const needle = foldName(q);
    const d = file.data;
    const everyone: PlayerRow[] = (cat.key === "batting" ? (post ? d?.post_batters : d?.batters) : (post ? d?.post_pitchers : d?.pitchers)) ?? [];
    // a player who changed teams counts for each of them (and so for each league)
    const teamsOf = (p: PlayerRow) => [p.team, ...(p.teams ?? [])].filter((a): a is string => !!a);
    const list = everyone.filter(
      (p) =>
        (!team || teamsOf(p).includes(team)) &&
        (!league || teamsOf(p).some((a) => teams[a]?.league === league)) &&
        (cat.key !== "pitching" || !role || (role === "sp") === isStarter(p)) &&
        (!needle || foldName(p.name ?? "").includes(needle)),
    );
    return sortRows(list, cat, sort, asc, teamGames);
  }, [file.data, post, q, team, league, role, teams, cat, sort, asc, teamGames]);

  if (file.isLoading || (!file.data && !file.error)) return <Loading what="Loading players" />;
  if (file.error || !file.data) return <Failed error={file.error} />;
  const shown = all || q || team ? rows : rows.slice(0, PAGE);
  const teamList = Object.values(teams).filter((t) => !league || t.league === league).sort((a, b) => a.name.localeCompare(b.name));
  const col = cat.cols.find((c) => c.key === sort);
  // the model's starter value is today's: only this season, and only the regular-season table
  const cols = past || post ? cat.cols.filter((c) => c.key !== "value" && c.key !== "exp_ip") : cat.cols;

  return (
    <section>
      <h1>Players</h1>
      <p className="muted">
        {file.data.season_label} {post ? "postseason" : "regular season"}, season totals. Tap a column to sort by it; tap a player for his game log and
        past seasons.
      </p>
      <div className="seg cat-seg" role="group" aria-label="Stat category">
        {CATEGORIES.map((c) => (
          <button key={c.key} type="button" aria-pressed={c.key === cat.key}
            onClick={() => set({ cat: c.key === "batting" ? null : c.key, sort: null, dir: null, all: null, role: null })}>
            {c.label}
          </button>
        ))}
      </div>
      <div className="filters">
        <SeasonSelect value={past?.season ?? null} seasons={seasons} current={current} onChange={(s) => setSeason(s)} label="Season" />
        {hasPost && (
          <select aria-label="Regular season or postseason" value={post ? "post" : "regular"} onChange={(e) => set({ phase: e.target.value === "post" ? "post" : null })}>
            <option value="regular">Regular season</option>
            <option value="post">Postseason</option>
          </select>
        )}
        <input type="search" placeholder="Search players" aria-label="Search players" value={q} onChange={(e) => set({ q: e.target.value })} />
        <LeagueSwitch
          value={league}
          // a team from the other league no longer fits: drop it
          onChange={(l) => set({ league: l || null, team: team && l && teams[team]?.league !== l ? null : team || null })}
        />
        <select aria-label="Team" value={team} onChange={(e) => set({ team: e.target.value })}>
          <option value="">{league ? `All ${league} teams` : "All teams"}</option>
          {teamList.map((t) => <option key={t.abbr} value={t.abbr}>{t.name}</option>)}
        </select>
        {cat.key === "pitching" && (
          <select aria-label="Starters or relievers" value={role} onChange={(e) => set({ role: e.target.value })}>
            <option value="">All pitchers</option>
            <option value="sp">Starters</option>
            <option value="rp">Relievers</option>
          </select>
        )}
      </div>
      {col?.min && (
        <p className="muted small qualify-note">
          Ranked on {col.label}: players with at least {col.min.what} a game {post ? "he played" : "his team has played"} (MLB's own minimum). Everyone
          else follows, unranked (in grey).
        </p>
      )}
      <div className="section">
        <StatTable rows={shown} cat={cat} cols={cols} sort={sort} asc={asc} onSort={sortBy} rank teamGames={teamGames} />
        {rows.length === 0 && <p className="muted pad-sm">No players match.</p>}
      </div>
      {shown.length < rows.length && (
        <button type="button" className="btn" onClick={() => set({ all: "1" })}>
          Show all {rows.length} players
        </button>
      )}
      <p className="muted small footnote">
        From ESPN's box scores. Regular-season AVG, OBP and SLG are ESPN's season figures as of each player's last game; postseason rates are worked
        out from the game lines. A player who changed teams shows his {past ? "last" : "current"} team and counts for every team he played for when you
        filter. See also <Link to="/ratings">team ratings</Link>.
      </p>
    </section>
  );
}
