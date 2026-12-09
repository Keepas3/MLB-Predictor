import { useMemo, useState } from "react";
import { Link } from "react-router";
import { usePlayers } from "../api";
import { CATEGORIES, firstAsc, sortRows, StatTable, type Category, type PlayerRow } from "./players";

/** A team's players this season, batting or pitching (everyone who played for the team, traded players too). */
export function TeamPlayerStats({ abbr }: { abbr: string }) {
  const players = usePlayers();
  const [cat, setCat] = useState<Category>(CATEGORIES[0]);
  const [sort, setSort] = useState<string>(CATEGORIES[0].sort);
  const [asc, setAsc] = useState(firstAsc(CATEGORIES[0], CATEGORIES[0].sort));
  const games = players.data?.team_games[abbr] ?? 0;
  const teamGames = useMemo(() => (p: PlayerRow) => games || (p.g ?? 0), [games]);
  const mine = useMemo(() => {
    const list: PlayerRow[] = (cat.key === "batting" ? players.data?.batters : players.data?.pitchers) ?? [];
    return list.filter((p) => p.team === abbr || !!p.teams?.includes(abbr));
  }, [players.data, abbr, cat]);
  const rows = useMemo(() => sortRows(mine, cat, sort, asc, teamGames), [mine, cat, sort, asc, teamGames]);
  if (!players.data || !players.data.batters.some((p) => p.team === abbr)) return null;
  const pick = (c: Category) => {
    setCat(c);
    setSort(c.sort);
    setAsc(firstAsc(c, c.sort));
  };
  const sortBy = (key: string) => {
    if (key === sort) setAsc(!asc);
    else {
      setSort(key);
      setAsc(firstAsc(cat, key));
    }
  };
  return (
    <div className="section">
      <div className="section-head">
        <h2>Player stats, {players.data.season_label}</h2>
        <Link className="small" to={`/players?team=${abbr}${cat.key === "batting" ? "" : `&cat=${cat.key}`}`}>Against the league →</Link>
      </div>
      <div className="seg cat-seg" role="group" aria-label="Stat category">
        {CATEGORIES.map((c) => (
          <button key={c.key} type="button" aria-pressed={c.key === cat.key} onClick={() => pick(c)}>{c.label}</button>
        ))}
      </div>
      <StatTable rows={rows} cat={cat} sort={sort} asc={asc} onSort={sortBy} teamGames={teamGames} showTeam={false} />
      <p className="muted small footnote">Regular season. A player who joined from another team shows his totals for both.</p>
    </div>
  );
}
