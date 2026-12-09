import { CartesianGrid, Line, LineChart, ReferenceLine, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import { pct } from "../format";
import type { BoxGroup, BoxLine, LiveBox, Situation } from "../live";
import { ordinal } from "../live";
import { ColTip, TeamLogo, TeamMark } from "./bits";
import { PlayerName } from "./players";

export { PlayerName };

type Box = NonNullable<LiveBox>;

// --- the line score ------------------------------------------------------------------

/** Runs inning by inning, then runs, hits and errors. */
export function LineScore({ box }: { box: Box }) {
  const innings = Math.max(9, box.innings);
  return (
    <div className="scroll-x">
      <table className="table compact linescore">
        <thead>
          <tr>
            <th />
            {Array.from({ length: innings }, (_, i) => <th className="num" key={i}>{i + 1}</th>)}
            <th className="num rhe-first"><ColTip label="R" tip="Runs." /></th>
            <th className="num"><ColTip label="H" tip="Hits." /></th>
            <th className="num"><ColTip label="E" tip="Errors: the fielding team's misplays." /></th>
          </tr>
        </thead>
        <tbody>
          {(["away", "home"] as const).map((s) => {
            const l = box.linescore[s];
            return (
              <tr key={s}>
                <td><TeamMark abbr={box.teams[s].abbr} link /></td>
                {Array.from({ length: innings }, (_, i) => (
                  // an inning not (yet) batted is blank; the home team that didn't need the bottom of the 9th gets an X
                  <td className="num" key={i}>
                    {l.runs[i] ?? (s === "home" && box.state === "post" && i === l.runs.length && i >= 8 ? "X" : "")}
                  </td>
                ))}
                <td className="num rhe-first"><b>{l.r ?? ""}</b></td>
                <td className="num">{l.h ?? ""}</td>
                <td className="num">{l.e ?? ""}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

/** "W: Misiorowski (2-0) · L: Rasmussen (2-1) · S: Megill (4)" */
export function Decisions({ box }: { box: Box }) {
  if (!box.decisions.length) return null;
  const words: Record<string, string> = { W: "Winning pitcher", L: "Losing pitcher", S: "Save" };
  return (
    <p className="decisions small">
      {box.decisions.map((d, i) => (
        <span key={d.role}>
          {i > 0 && <span className="muted"> · </span>}
          <b title={words[d.role]}>{d.role}:</b> {d.name}
          {d.record && <span className="muted"> ({d.record})</span>}
        </span>
      ))}
    </p>
  );
}

// --- where a live game stands --------------------------------------------------------

/** The bases, the count and the outs, with who is batting and pitching. */
export function LiveSituation({ situation }: { situation: Situation | null | undefined }) {
  if (!situation) return null;
  const s = situation;
  const base = (on: boolean, x: number, y: number, label: string) => (
    <rect x={x} y={y} width={10} height={10} transform={`rotate(45 ${x + 5} ${y + 5})`} className={on ? "base on" : "base"}>
      <title>{`${label}: ${on ? "runner" : "empty"}`}</title>
    </rect>
  );
  return (
    <div className="situation small" aria-label="Where the game stands">
      <svg width={40} height={30} viewBox="0 0 40 30" aria-hidden>
        {base(s.onSecond, 15, 2, "Second")}
        {base(s.onThird, 4, 13, "Third")}
        {base(s.onFirst, 26, 13, "First")}
      </svg>
      <span>
        <b>{s.balls}-{s.strikes}</b>, {s.outs} out{s.outs === 1 ? "" : "s"}
      </span>
      {(s.batter || s.pitcher) && (
        <span className="muted">
          {s.batter && <>At bat: {s.batter}</>}
          {s.batter && s.pitcher && " · "}
          {s.pitcher && <>Pitching: {s.pitcher}</>}
        </span>
      )}
    </div>
  );
}

// --- scoring summary -----------------------------------------------------------------

/** Every run-scoring play in order, half-inning by half-inning, with the running score. */
export function ScoringSummary({ box }: { box: Box }) {
  if (!box.scoring.length) return null;
  const { home, away } = { home: box.teams.home.abbr, away: box.teams.away.abbr };
  const halves: string[] = [];
  for (const s of box.scoring) {
    const key = `${s.half} ${ordinal(s.inning)}`;
    if (!halves.includes(key)) halves.push(key);
  }
  return (
    <div className="section">
      <h2>Scoring summary</h2>
      <div className="scroll-x">
        <table className="table compact scoring-table">
          <thead>
            <tr>
              <th>Play</th>
              <th className="num"><TeamMark abbr={away} size={16} /></th>
              <th className="num"><TeamMark abbr={home} size={16} /></th>
            </tr>
          </thead>
          {halves.map((h) => (
            <tbody key={h}>
              <tr className="date-row"><th colSpan={3} scope="colgroup">{h}</th></tr>
              {box.scoring.filter((s) => `${s.half} ${ordinal(s.inning)}` === h).map((s, i) => (
                <tr key={i}>
                  <td>
                    <span className="scoring-play">
                      {s.team && <TeamLogo abbr={s.team} size={18} alt={s.team} />}
                      <span className="muted">{s.text}</span>
                    </span>
                  </td>
                  <td className={`num ${s.team === away ? "strong" : "muted"}`}>{s.away}</td>
                  <td className={`num ${s.team === home ? "strong" : "muted"}`}>{s.home}</td>
                </tr>
              ))}
            </tbody>
          ))}
        </table>
      </div>
    </div>
  );
}

// --- win chance through the game -----------------------------------------------------

/** ESPN's win chance for the home team after every play, with our pre-game forecast as a dashed line.
 * `forecast`: the home team's pre-game chance (not for games from before the site's forecasts). */
export function WinChanceChart({ box, forecast }: { box: Box; forecast?: number }) {
  if (box.winProb.length < 2) return null;
  const { home, away } = { home: box.teams.home.abbr, away: box.teams.away.abbr };
  const innings = Math.max(9, box.innings);
  // half-innings: each inning spans two units; its label sits in the middle
  const mids = Array.from({ length: innings }, (_, i) => i * 2 + 1);
  const starts = Array.from({ length: innings - 1 }, (_, i) => (i + 1) * 2);
  const last = box.winProb[box.winProb.length - 1].home;
  const leading = (p: number) => (p >= 0.5 ? `${home} ${pct(p)}` : `${away} ${pct(1 - p)}`);
  return (
    <div className="section">
      <div className="section-head">
        <h2>Win chance during the game</h2>
        {box.state === "in" && <span className="small"><span className="live-dot">Now</span> {leading(last)}</span>}
      </div>
      <div className="chart-legend small">
        <span><i className="swatch" style={{ background: "var(--series-1)" }} />{home} win chance (ESPN), after each play</span>
        {forecast !== undefined && (
          <span><i className="swatch dashed" />Our forecast before first pitch: {leading(forecast)}</span>
        )}
      </div>
      <div className="chart" style={{ height: 200 }}>
        <ResponsiveContainer>
          <LineChart data={box.winProb} margin={{ top: 8, right: 12, bottom: 0, left: 0 }}>
            <CartesianGrid stroke="var(--grid)" vertical={false} />
            <XAxis
              type="number"
              dataKey="t"
              domain={[0, innings * 2]}
              ticks={mids}
              tickFormatter={(t: number) => String((t + 1) / 2)}
              tickLine={false}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
            />
            <YAxis
              domain={[0, 1]}
              ticks={[0, 0.5, 1]}
              width={42}
              stroke="var(--axis)"
              tick={{ fill: "var(--text-secondary)", fontSize: 12 }}
              tickFormatter={(v: number) => (v === 1 ? home : v === 0 ? away : "50%")}
            />
            {starts.map((s) => <ReferenceLine key={s} x={s} stroke="var(--axis)" strokeOpacity={0.35} />)}
            <ReferenceLine y={0.5} stroke="var(--axis)" />
            {forecast !== undefined && <ReferenceLine y={forecast} stroke="var(--series-2)" strokeDasharray="4 3" />}
            <Tooltip
              contentStyle={{ background: "var(--surface-2)", border: "1px solid var(--border)", borderRadius: 8 }}
              labelFormatter={(_, items) => items?.[0]?.payload?.label ?? ""}
              formatter={(v) => [leading(Number(v)), "Win chance"]}
            />
            <Line type="stepAfter" dataKey="home" stroke="var(--series-1)" strokeWidth={2} dot={false} activeDot={{ r: 4 }} isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
      <p className="muted small">Innings along the bottom. The higher the line, the better {home}'s chance; the lower, the better {away}'s.</p>
    </div>
  );
}

// --- team stats ----------------------------------------------------------------------

type Stats = Record<string, string>;
interface Row {
  label: string;
  /** the ESPN stat (group.name) the two sides are compared on */
  key: string;
  /** fewer is better (errors, strikeouts at the plate) */
  lower?: boolean;
  /** what is printed under it */
  sub?: (s: Stats) => string | undefined;
}

const ROWS: Row[] = [
  { label: "Hits", key: "batting.hits", sub: (s) => s["batting.atBats"] && `in ${s["batting.atBats"]} at bats` },
  {
    label: "Extra-base hits",
    key: "batting.extraBaseHits",
    sub: (s) => (s["batting.doubles"] !== undefined ? `${s["batting.doubles"]} 2B, ${s["batting.triples"] ?? 0} 3B, ${s["batting.homeRuns"] ?? 0} HR` : undefined),
  },
  { label: "Walks", key: "batting.walks", sub: (s) => (Number(s["batting.hitByPitch"]) ? `plus ${s["batting.hitByPitch"]} hit by pitch` : undefined) },
  { label: "Strikeouts (batting)", key: "batting.strikeouts", lower: true },
  { label: "Stolen bases", key: "batting.stolenBases", sub: (s) => (Number(s["batting.caughtStealing"]) ? `${s["batting.caughtStealing"]} caught stealing` : undefined) },
  { label: "Left on base", key: "batting.runnersLeftOnBase", lower: true },
  { label: "Errors", key: "fielding.errors", lower: true },
  { label: "Pitches thrown", key: "pitching.pitches", lower: true, sub: (s) => s["pitching.strikes"] && `${s["pitching.strikes"]} strikes` },
];

const statNum = (s: Stats, key: string) => (s[key] === undefined || s[key] === "" ? NaN : Number(s[key]));

/** Both teams' numbers side by side, the better one of each pair in bold. */
export function TeamStats({ box }: { box: Box }) {
  const a = box.teams.away.stats, h = box.teams.home.stats;
  const rows = ROWS.filter((r) => Number.isFinite(statNum(a, r.key)) && Number.isFinite(statNum(h, r.key)));
  if (rows.length === 0) return null;
  return (
    <div className="section">
      <h2>Team stats</h2>
      <div className="stat-head">
        <TeamMark abbr={box.teams.away.abbr} size={24} label="short" link />
        <TeamMark abbr={box.teams.home.abbr} size={24} label="short" link />
      </div>
      {rows.map((r) => {
        const va = statNum(a, r.key), vh = statNum(h, r.key);
        const max = Math.max(va, vh, 1);
        const better = va === vh ? null : (va > vh) !== !!r.lower ? "away" : "home";
        const cell = (side: "away" | "home", v: number, s: Stats) => (
          <div className={`stat-val stat-${side} ${better && better !== side ? "worse" : ""}`}>
            <b>{v}</b>
            {r.sub?.(s) && <span className="muted small">{r.sub(s)}</span>}
          </div>
        );
        return (
          <div className="stat-row" key={r.label}>
            {cell("away", va, a)}
            <div className="stat-mid">
              <div className="small muted">{r.label}</div>
              <div className="stat-bars" aria-hidden>
                <span className="stat-half away"><span className={`stat-bar ${better === "home" ? "worse" : ""}`} style={{ width: `${(va / max) * 100}%` }} /></span>
                <span className="stat-half home"><span className={`stat-bar ${better === "away" ? "worse" : ""}`} style={{ width: `${(vh / max) * 100}%` }} /></span>
              </div>
            </div>
            {cell("home", vh, h)}
          </div>
        );
      })}
    </div>
  );
}

// --- box score -----------------------------------------------------------------------

/** What ESPN's column labels mean. */
const LABEL_TIPS: Record<string, string> = {
  "H-AB": "Hits / at bats.",
  AB: "At bats.",
  R: "Runs scored (batting) or allowed (pitching).",
  H: "Hits (batting) or hits allowed (pitching).",
  RBI: "Runs batted in.",
  HR: "Home runs (hit, or allowed).",
  BB: "Walks (drawn, or issued).",
  K: "Strikeouts.",
  "#P": "Pitches seen.",
  AVG: "Season batting average, through this game.",
  OBP: "Season on-base percentage, through this game.",
  SLG: "Season slugging percentage, through this game.",
  IP: "Innings pitched: 5.2 is five innings and two outs.",
  ER: "Earned runs: runs that scored without the help of an error.",
  "PC-ST": "Pitches thrown and strikes among them.",
  ERA: "Season earned run average, through this game: earned runs per nine innings.",
  PC: "Pitch count.",
};

/** The first number in a stat ("2-4" -> 2, "--" -> NaN). */
export function statValue(v: string | undefined): number {
  const m = /-?\d+(\.\d+)?/.exec(v ?? "");
  return m ? Number(m[0]) : NaN;
}

/** Both lineups, then both pitching staffs, each in the order they played. */
export function BoxScore({ box }: { box: Box }) {
  const groups: { key: "batting" | "pitching"; title: string }[] = [
    { key: "batting", title: "Batting" },
    { key: "pitching", title: "Pitching" },
  ];
  return (
    <div className="section">
      <h2>Box score {box.state === "in" && <span className="live-dot small">live</span>}</h2>
      <LineScore box={box} />
      <Decisions box={box} />
      {groups.map((g) => (
        <div className="box-group" key={g.key}>
          <h3>{g.title}</h3>
          {(["away", "home"] as const).map((s) => {
            const group = box.teams[s][g.key];
            return group ? <GroupTable key={s} abbr={box.teams[s].abbr} group={group} /> : null;
          })}
        </div>
      ))}
      <p className="muted small">Substitutes are indented under the player they replaced. AVG, OBP, SLG and ERA are season figures through this game.</p>
    </div>
  );
}

function NameCell({ p, batting }: { p: BoxLine; batting: boolean }) {
  return (
    <td className={`nowrap ${batting && !p.starter ? "sub-row" : ""}`}>
      <PlayerName id={p.id} name={p.name} /> <span className="muted small">{p.pos}</span>
      {p.note && <span className="muted small"> ({p.note})</span>}
    </td>
  );
}

function GroupTable({ abbr, group }: { abbr: string; group: BoxGroup }) {
  const batting = group.name === "batting";
  return (
    <div className="scroll-x">
      <table className="table compact box-table">
        <thead>
          <tr>
            <th><TeamMark abbr={abbr} size={18} link /></th>
            {group.labels.map((l) => (
              <th className="num" key={l}>
                <ColTip label={l} tip={LABEL_TIPS[l] ?? l} />
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {group.players.map((p, i) => (
            <tr key={p.id ?? `${p.name}-${i}`}>
              <NameCell p={p} batting={batting} />
              {group.labels.map((l) => <td className="num" key={l}>{p.stats[l]}</td>)}
            </tr>
          ))}
          {group.totals && group.players.length > 1 && (
            <tr className="totals-row">
              <td className="muted">Team</td>
              {group.labels.map((l, i) => <td className="num muted" key={l}>{group.totals?.[i] ?? ""}</td>)}
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
