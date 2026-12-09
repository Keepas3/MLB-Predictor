import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useRatings } from "../api";
import { asLeague, ColTip, Failed, LeagueSwitch, Loading, TeamLogo, WinLoss } from "../components/bits";
import { num, parkPct, shortDate, signed } from "../format";

type SortKey = "rank" | "name" | "division" | "record" | "net" | "off" | "def" | "park";

export function RatingsPage() {
  const ratings = useRatings();
  const [sort, setSort] = useState<SortKey>("rank");
  const [asc, setAsc] = useState(true);
  const [params, setParams] = useSearchParams();
  const league = asLeague(params.get("league"));
  if (ratings.isLoading) return <Loading />;
  if (ratings.error || !ratings.data) return <Failed error={ratings.error} />;
  const r = ratings.data;
  type Team = (typeof r.teams)[number];
  // rank, names and divisions read best first going up; the numbers, highest first going down
  const firstAsc = (k: SortKey) => k === "rank" || k === "name" || k === "division";
  const value = (t: Team): number | string =>
    sort === "name" ? t.name
    : sort === "division" ? `${t.league} ${t.division}`
    : sort === "record" ? (t.win_share ?? 0)
    : sort === "rank" ? t.rank
    : sort === "park" ? (t.park ?? 1)
    : t[sort];
  const rows = r.teams
    .filter((t) => !league || t.league === league)
    .sort((a, b) => {
      const va = value(a), vb = value(b);
      const c = typeof va === "string" ? va.localeCompare(String(vb)) : va - (vb as number);
      return (asc ? c : -c) || a.rank - b.rank;
    });
  const sortBy = (k: SortKey) => {
    if (k === sort) setAsc(!asc);
    else {
      setSort(k);
      setAsc(firstAsc(k));
    }
  };
  const header = (key: SortKey, label: string, tip: string, extra = "") => {
    const arrow = sort === key ? <span className="sort-arrow" aria-hidden>{asc ? "▲" : "▼"}</span> : null;
    const right = extra.includes("num");
    return (
      <th className={extra} aria-sort={sort === key ? (asc ? "ascending" : "descending") : undefined}>
        <ColTip label={<>{right && arrow}{label}{!right && arrow}</>} tip={tip} onClick={() => sortBy(key)} />
      </th>
    );
  };
  return (
    <section>
      <h1>Power ratings</h1>
      <p className="muted">
        How many runs a game each team is better or worse than an average one, from this and past seasons' scores, recent games counting most, every
        result judged against the opponent and the park it was played in. As of {r.as_of ? shortDate(r.as_of) : "–"}. Home field is worth{" "}
        {num(r.home_field, 2)} runs; an average team scores {num(r.league_runs, 2)} a game.
      </p>
      <div className="filters">
        <LeagueSwitch value={league} onChange={(l) => setParams(l ? { league: l } : {}, { replace: true })} />
        {league && <span className="muted small filters-note"># is the rank across both leagues</span>}
      </div>
      <div className="section scroll-x">
        <table className="table">
          <thead>
            <tr>
              {header("rank", "#", "Power rank: the order across both leagues by net rating, best first.", "num sticky-1")}
              {header("name", "Team", "Sort by name. Tap a team for its page.", "sticky-2")}
              {header("division", "Division", "League and division.", "wide-only")}
              {header("record", "Record", "Wins and losses this season; sorted by the share of games won.", "num wide-only")}
              {header("net", "Net", "Net rating: how many runs of margin a game the team is better (+) or worse (−) than an average team, in an average park. Offense plus defense.", "num")}
              {header("off", "Offense", "Runs scored per game compared with an average team, against average pitching in an average park. Higher is better.", "num")}
              {header("def", "Defense", "Runs kept off the board per game compared with an average team: pitching and fielding together. Higher is better (fewer allowed).", "num")}
              {header("park", "Park", "The home park's run factor: how many more (+) or fewer (−) runs are scored there than in an average park, from years of games.", "num wide-only")}
            </tr>
          </thead>
          <tbody>
            {rows.map((t) => (
              <tr key={t.abbr}>
                <td className="num sticky-1">{t.rank}</td>
                <td className="nowrap sticky-2">
                  <Link to={`/team/${t.abbr}`} className="team-cell">
                    <TeamLogo abbr={t.abbr} />
                    <span className="wide-only">{t.name}</span>
                    <span className="narrow-only">{t.abbr}</span>
                  </Link>
                </td>
                <td className="wide-only muted nowrap">{t.league} {t.division}</td>
                <td className="num wide-only"><WinLoss record={t.record} /></td>
                <td className="num"><NetBar value={t.net} /></td>
                <td className="num">{signed(t.off, 2)}</td>
                <td className="num">{signed(t.def, 2)}</td>
                <td className="num wide-only" title={t.venue ?? undefined}>{parkPct(t.park)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">
        A baseball season is long, but single games are noisy: the best team wins about 60% of its games. Early in a season the ratings lean on last
        season's. Starting pitchers aren't in these numbers; the forecasts add them game by game.
      </p>
    </section>
  );
}

function NetBar({ value }: { value: number }) {
  const w = Math.min(Math.abs(value) / 1.5, 1) * 50;
  return (
    <span className="netbar" title={signed(value, 2)}>
      <span className="netbar-track">
        <span className="breakdown-mid" />
        <span className={`breakdown-fill ${value >= 0 ? "pos" : "neg"}`} style={value >= 0 ? { left: "50%", width: `${w}%` } : { right: "50%", width: `${w}%` }} />
      </span>
      <span className="netbar-value">{signed(value, 2)}</span>
    </span>
  );
}
