import { useState, type ReactNode } from "react";
import { Link, useParams } from "react-router";
import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { StarterRow } from "../api";
import { NotFound, useTeam } from "../api";
import { TeamInjuries } from "../components/Breakdown";
import { GameCard } from "../components/GameCard";
import { RosterTable } from "../components/RosterTable";
import { TeamPlayerStats } from "../components/TeamPlayerStats";
import { ColTip, Failed, Loading, TeamLogo, WinLoss } from "../components/bits";
import { PlayerName } from "../components/players";
import { etDate, num, parkPct, shortDate, signed } from "../format";

const LEAGUES: Record<string, string> = { AL: "American League", NL: "National League" };

export function TeamPage() {
  const { abbr = "" } = useParams();
  const team = useTeam(abbr);
  const [showAll, setShowAll] = useState(false);
  const [allResults, setAllResults] = useState(false);
  if (team.isLoading) return <Loading />;
  if (team.error instanceof NotFound) return <div className="empty">Unknown team. <Link to="/ratings">All teams</Link></div>;
  if (team.error || !team.data) return <Failed error={team.error} />;
  const t = team.data;
  const today = etDate();
  const upcoming = t.schedule.filter((g) => g.state !== "post" && g.date >= today);
  const played = t.schedule.filter((g) => g.state === "post").reverse();
  const nets = t.history.map((h) => h.net);
  const lo = Math.floor(Math.min(...nets, 0) * 2) / 2, hi = Math.ceil(Math.max(...nets, 0) * 2) / 2;
  const ticks = Array.from({ length: Math.round((hi - lo) / 0.5) + 1 }, (_, i) => lo + i * 0.5);
  const division = `${t.team.league} ${t.team.division}`;

  return (
    <section>
      <header className="team-hero">
        <TeamLogo abbr={t.team.abbr} size={64} />
        <div>
          <h1>{t.team.name}</h1>
          <div className="muted">
            <WinLoss record={t.rating.record} /> · {LEAGUES[t.team.league] ?? t.team.league} {t.team.division} · power rank #{t.rank} of 30
          </div>
        </div>
      </header>

      <div className="stat-tiles">
        <Tile label="Net rating" value={signed(t.rating.net, 2)} hint="runs of margin a game vs an average team" />
        <Tile label="Offense" value={signed(t.rating.off, 2)} hint="runs scored a game vs average" />
        <Tile label="Defense" value={signed(t.rating.def, 2)} hint="runs allowed a game, higher is better" />
        <Tile
          label="Home park"
          value={t.park ? parkPct(t.park.factor) : "–"}
          hint={t.park ? `runs at ${t.park.venue ?? "home"} vs an average park` : "not enough games yet"}
        />
      </div>

      {t.history.length > 1 && (
        <div className="section">
          <h2>Net rating this season</h2>
          <div className="chart" style={{ height: 220 }}>
            <ResponsiveContainer>
              <LineChart data={t.history} margin={{ top: 8, right: 16, bottom: 0, left: 0 }}>
                <CartesianGrid stroke="var(--grid)" vertical={false} />
                <XAxis dataKey="date" tickFormatter={shortDate} stroke="var(--axis)" tick={{ fill: "var(--text-secondary)", fontSize: 12 }} minTickGap={40} />
                <YAxis
                  stroke="var(--axis)"
                  tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
                  width={40}
                  domain={[lo, hi]}
                  ticks={ticks}
                  tickFormatter={(v: number) => signed(v, 1)}
                />
                <ReferenceLine y={0} stroke="var(--axis)" />
                <Tooltip
                  contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8 }}
                  labelFormatter={(d) => `Before the games of ${shortDate(String(d))}`}
                  formatter={(v) => [signed(Number(v), 2), "Net rating"]}
                />
                <Line type="monotone" dataKey="net" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
              </LineChart>
            </ResponsiveContainer>
          </div>
          <p className="muted small">The rating going into each game day, in runs of margin a game against an average team.</p>
        </div>
      )}

      {t.rotation.length > 0 && <Rotation rows={t.rotation} />}

      {upcoming.length > 0 && (
        <>
          <div className="section-head">
            <h2>Schedule</h2>
            {upcoming.length > 4 && (
              <button type="button" className="link-btn small" onClick={() => setShowAll(!showAll)}>{showAll ? "Next four" : `All ${upcoming.length} left`}</button>
            )}
          </div>
          <div className="grid">{(showAll ? upcoming : upcoming.slice(0, 4)).map((g) => <GameCard key={g.id} g={g} dated />)}</div>
        </>
      )}

      <div className="section">
        <h2>Injury report</h2>
        <TeamInjuries team={t.team.abbr} injuries={t.injuries} gameDate={today} />
      </div>

      {played.length > 0 && (
        <>
          <div className="section-head">
            <h2>Results</h2>
            {played.length > 8 && (
              <button type="button" className="link-btn small" onClick={() => setAllResults(!allResults)}>
                {allResults ? "Latest eight" : `All ${played.length} games`}
              </button>
            )}
          </div>
          <div className="grid">{(allResults ? played : played.slice(0, 8)).map((g) => <GameCard key={g.id} g={g} dated />)}</div>
        </>
      )}

      <TeamPlayerStats abbr={t.team.abbr} />

      <div className="section">
        <h2>Roster</h2>
        <RosterTable roster={t.roster} />
      </div>
      <p className="muted small">{division}. <Link to={`/?league=${t.team.league}`}>Standings</Link></p>
    </section>
  );
}

/** The pitchers who started for the team this season: their lines and what the model makes of each today. */
function Rotation({ rows }: { rows: StarterRow[] }) {
  const [all, setAll] = useState(false);
  const shown = all ? rows : rows.slice(0, 6);
  return (
    <div className="section">
      <div className="section-head">
        <h2>Starting pitchers</h2>
        {rows.length > 6 && <button type="button" className="link-btn small" onClick={() => setAll(!all)}>{all ? "Fewer" : `All ${rows.length}`}</button>}
      </div>
      <div className="scroll-x">
        <table className="table compact">
          <thead>
            <tr>
              <th>Pitcher</th>
              <th className="num"><ColTip label="GS" tip="Games started this season, postseason included." /></th>
              <th className="num"><ColTip label="IP" tip="Innings pitched in all his games this season, relief and postseason included: 172.1 is 172 innings and one out." /></th>
              <th className="num"><ColTip label="ERA" tip="Earned runs per nine innings, over the same games." /></th>
              <th className="num wide-only"><ColTip label="K/9" tip="Strikeouts per nine innings." /></th>
              <th className="num wide-only"><ColTip label="BB/9" tip="Walks per nine innings." /></th>
              <th className="num wide-only"><ColTip label="HR/9" tip="Home runs allowed per nine innings." /></th>
              <th className="num"><ColTip label="Model" tip="The model's view of him today: runs per nine innings against an average starter (negative is better). This is what the forecasts use when he starts." /></th>
              <th className="num"><ColTip label="Exp IP" tip="Innings the model expects from him in a start." /></th>
              <th className="num wide-only">Last start</th>
            </tr>
          </thead>
          <tbody>
            {shown.map((p) => (
              <tr key={p.id}>
                <td className="nowrap"><PlayerName id={p.id} name={p.name} /> <span className="muted small">{p.throws ? `${p.throws}HP` : ""}</span></td>
                <td className="num">{p.gs}</td>
                <td className="num">{p.ip}</td>
                <td className="num">{num(p.era, 2)}</td>
                <td className="num wide-only">{num(p.k9, 1)}</td>
                <td className="num wide-only">{num(p.bb9, 1)}</td>
                <td className="num wide-only">{num(p.hr9, 1)}</td>
                <td className={`num ${p.value < -0.05 ? "pts-win" : p.value > 0.05 ? "pts-lose" : ""}`}>{signed(p.value, 2)}</td>
                <td className="num">{num(p.exp_ip, 1)}</td>
                <td className="num wide-only muted">{p.last_start ? shortDate(p.last_start) : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="muted small">Most starts first. Green: better than an average starter by the model's reckoning; red: worse.</p>
    </div>
  );
}

function Tile({ label, value, hint }: { label: string; value: ReactNode; hint: string }) {
  return (
    <div className="tile">
      <div className="tile-label">{label}</div>
      <div className="tile-value">{value}</div>
      <div className="tile-hint muted small">{hint}</div>
    </div>
  );
}
