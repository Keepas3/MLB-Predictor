import { useState } from "react";
import { Link, useParams } from "react-router";
import type { LogLine, PlayerFile, SeasonBatting, SeasonPitching } from "../api";
import { NotFound, usePlayer } from "../api";
import { ColTip, Failed, Loading, StatusPill, TeamLogo, TeamMark } from "../components/bits";
import type { Category, Totals } from "../components/players";
import { BATTING, Headshot, isPitcher, PITCHING, positionName } from "../components/players";
import { num, sameWord, shortDate, signed } from "../format";

const LOG_PAGE = 10;

const TILE_NAMES: Record<string, string> = {
  avg: "Batting average", hr: "Home runs", rbi: "Runs batted in", ops: "OPS",
  era: "ERA", k: "Strikeouts", ip: "Innings", whip: "WHIP",
};

type Line = SeasonBatting | SeasonPitching;

export function PlayerPage() {
  const { id = "" } = useParams();
  const player = usePlayer(id);
  if (player.isLoading) return <Loading what="Loading player" />;
  if (player.error instanceof NotFound) return <div className="empty">No page for this player. <Link to="/players">All players</Link></div>;
  if (player.error || !player.data) return <Failed error={player.error} />;
  const p = player.data;
  const bat = p.batting.find((s) => s.season === p.season && s.type === 2);
  const pit = p.pitching.find((s) => s.season === p.season && s.type === 2);
  // a pitcher's page leads with pitching (and a two-way player's with whichever he did more of)
  const pitcherFirst = isPitcher(p.pos) || (!!pit && (pit.outs ?? 0) / 3 > (bat?.pa ?? 0) / 4.3);
  const tiles: [Category, Line | undefined][] = pitcherFirst ? [[PITCHING, pit], [BATTING, bat]] : [[BATTING, bat], [PITCHING, pit]];
  const [first, second] = tiles;
  const lead = first[1] ? first : second[1] ? second : null;

  return (
    <section>
      <Link to="/players" className="small back-link">← All players</Link>
      <Hero p={p} />
      {p.injury && <InjuryNote injury={p.injury} />}
      {p.model && <ModelNote model={p.model} />}
      {lead ? (
        <Tiles cat={lead[0]} t={lead[1]!} label={p.season_label} />
      ) : p.on_roster ? (
        <p className="empty">No stats in {p.season_label} yet.</p>
      ) : null}
      {p.log.length > 0 && <GameLog log={p.log} label={p.season_label} pitcherFirst={pitcherFirst} />}
      {(p.batting.length > 0 || p.pitching.length > 0) && <Seasons p={p} pitcherFirst={pitcherFirst} />}
    </section>
  );
}

function Hero({ p }: { p: PlayerFile }) {
  const hands = [p.bats ? `Bats ${p.bats === "S" ? "both" : p.bats}` : null, p.throws ? `throws ${p.throws}` : null].filter(Boolean).join(", ");
  const bio = [
    p.age ? `Age ${p.age}` : null,
    p.height,
    p.weight,
    hands || null,
    p.experience === 0 ? "Rookie" : p.experience ? `${p.experience} season${p.experience === 1 ? "" : "s"} in the majors` : null,
  ].filter(Boolean);
  const lastSeason = [...p.batting, ...p.pitching].reduce((m, l) => Math.max(m, l.season), 0);
  return (
    <header className="player-hero">
      {/* ESPN says whether a roster player has a headshot; for anyone else, try */}
      <Headshot id={p.id} name={p.name} tryLoad={p.headshot || !p.on_roster} />
      <div>
        <h1>{p.name}</h1>
        <div className="player-meta">
          {p.team && <TeamMark abbr={p.team} label="full" size={22} link />}
          {p.jersey && <span>#{p.jersey}</span>}
          {p.pos && <span>{positionName(p.pos)}</span>}
        </div>
        {bio.length > 0 && <div className="muted small">{bio.join(" · ")}</div>}
        {!p.on_roster && (
          <div className="muted small">Not on a current roster{lastSeason ? `; last played in ${lastSeason}${p.team ? ", for the team shown" : ""}` : ""}.</div>
        )}
        <a className="muted small" href={`https://www.espn.com/mlb/player/_/id/${p.id}`} target="_blank" rel="noopener noreferrer">
          ESPN profile ↗
        </a>
      </div>
    </header>
  );
}

function InjuryNote({ injury }: { injury: NonNullable<PlayerFile["injury"]> }) {
  const what = [sameWord(injury.injury, injury.status) ? null : injury.injury, injury.return_date ? `est. return ${shortDate(injury.return_date)}` : null];
  return (
    <div className="card injury-note">
      <StatusPill status={injury.status} /> {what.filter(Boolean).join(", ")}
      {injury.comment && <p className="muted small">{injury.comment}</p>}
    </div>
  );
}

/** What the forecasts assume when he starts. */
function ModelNote({ model }: { model: NonNullable<PlayerFile["model"]> }) {
  return (
    <div className="card model-note small">
      <b>In the forecasts:</b> {signed(model.value, 2)} runs per nine innings against an average starter (negative is better), and about{" "}
      {num(model.exp_ip, 1)} innings a start.{" "}
      <span className="muted">
        From {model.starts} start{model.starts === 1 ? "" : "s"} on file, recent ones counting most: his strikeouts, walks and home runs
        ({signed(model.v_fip, 2)}) and the runs he allowed ({signed(model.v_ra, 2)}), each pulled toward average until there are enough starts to
        trust it.
      </span>
    </div>
  );
}

/** This season's headline numbers in his main category. */
function Tiles({ cat, t, label }: { cat: Category; t: Line; label: string }) {
  const cols = cat.tiles.map((k) => cat.cols.find((c) => c.key === k)).filter((c) => !!c);
  return (
    <>
      <h2 className="page-section">{label} {cat.label.toLowerCase()} <span className="muted small">{t.g} game{t.g === 1 ? "" : "s"}</span></h2>
      <div className="stat-tiles">
        {cols.map((c) => (
          <div className="tile" key={c.key}>
            <div className="tile-label">{TILE_NAMES[c.key] ?? c.label}</div>
            <div className="tile-value">{c.show(t as Totals)}</div>
          </div>
        ))}
      </div>
    </>
  );
}

const scoreText = (score: string) => score.replace("-", "–");

type LogCol = { key: string; label: string; tip: string; show: (l: LogLine) => string };
const BAT_LOG: LogCol[] = [
  { key: "pos", label: "Pos", tip: "Position played.", show: (l) => l.bat?.pos ?? "" },
  { key: "ab", label: "AB", tip: "At bats.", show: (l) => String(l.bat?.ab ?? 0) },
  { key: "r", label: "R", tip: "Runs.", show: (l) => String(l.bat?.r ?? 0) },
  { key: "h", label: "H", tip: "Hits.", show: (l) => String(l.bat?.h ?? 0) },
  { key: "hr", label: "HR", tip: "Home runs.", show: (l) => String(l.bat?.hr ?? 0) },
  { key: "rbi", label: "RBI", tip: "Runs batted in.", show: (l) => String(l.bat?.rbi ?? 0) },
  { key: "bb", label: "BB", tip: "Walks.", show: (l) => String(l.bat?.bb ?? 0) },
  { key: "k", label: "K", tip: "Strikeouts.", show: (l) => String(l.bat?.k ?? 0) },
];
const PIT_LOG: LogCol[] = [
  { key: "dec", label: "Dec", tip: "Decision: W win, L loss, S save, H hold, BS blown save.", show: (l) => l.pit?.dec ?? "" },
  { key: "ip", label: "IP", tip: "Innings pitched: 5.2 is five innings and two outs.", show: (l) => l.pit?.ip ?? "0.0" },
  { key: "h", label: "H", tip: "Hits allowed.", show: (l) => String(l.pit?.h ?? 0) },
  { key: "r", label: "R", tip: "Runs allowed.", show: (l) => String(l.pit?.r ?? 0) },
  { key: "er", label: "ER", tip: "Earned runs allowed.", show: (l) => String(l.pit?.er ?? 0) },
  { key: "bb", label: "BB", tip: "Walks.", show: (l) => String(l.pit?.bb ?? 0) },
  { key: "k", label: "K", tip: "Strikeouts.", show: (l) => String(l.pit?.k ?? 0) },
  { key: "hr", label: "HR", tip: "Home runs allowed.", show: (l) => String(l.pit?.hr ?? 0) },
  { key: "pc", label: "PC", tip: "Pitch count.", show: (l) => (l.pit?.pc != null ? String(l.pit.pc) : "") },
];

/** This season's games, newest first: batting, pitching or both (a two-way player). */
function GameLog({ log, label, pitcherFirst }: { log: LogLine[]; label: string; pitcherFirst: boolean }) {
  const [all, setAll] = useState(false);
  const shown = all ? log : log.slice(0, LOG_PAGE);
  const hasBat = log.some((l) => l.bat), hasPit = log.some((l) => l.pit);
  const groups: { key: string; label: string; cols: LogCol[]; on: (l: LogLine) => boolean }[] = [];
  const batG = { key: "bat", label: "Batting", cols: BAT_LOG, on: (l: LogLine) => !!l.bat };
  const pitG = { key: "pit", label: "Pitching", cols: PIT_LOG, on: (l: LogLine) => !!l.pit };
  if (pitcherFirst) {
    if (hasPit) groups.push(pitG);
    if (hasBat) groups.push(batG);
  } else {
    if (hasBat) groups.push(batG);
    if (hasPit) groups.push(pitG);
  }
  return (
    <>
      <h2 className="page-section">Game log, {label}</h2>
      <div className="section">
        <div className="scroll-x">
          <table className="table compact log-table">
            <thead>
              {groups.length > 1 && (
                <tr className="group-row">
                  <th className="sticky-0" />
                  <th colSpan={2} />
                  {groups.map((g) => <th key={g.key} colSpan={g.cols.length} className="group-head">{g.label}</th>)}
                </tr>
              )}
              <tr>
                <th className="sticky-0">Date</th>
                <th>Opp</th>
                <th>Result</th>
                {groups.map((g) => g.cols.map((c, i) => (
                  <th key={`${g.key}-${c.key}`} className={`num${i === 0 && groups.length > 1 ? " group-start" : ""}`}>
                    <ColTip label={c.label} tip={c.tip} />
                  </th>
                )))}
              </tr>
            </thead>
            <tbody>
              {shown.map((g) => (
                <tr key={g.id}>
                  <td className="sticky-0 nowrap">{shortDate(g.date)}</td>
                  <td className="nowrap">
                    <span className="muted at-vs">{g.home ? "vs" : "@"}</span> <TeamMark abbr={g.opp} size={18} link />
                  </td>
                  <td className="nowrap">
                    {g.result && g.score ? (
                      <>
                        <span className={`form-box form-${g.result}`}>{g.result}</span>{" "}
                        <Link to={`/game/${g.id}`}>{scoreText(g.score)}</Link>
                      </>
                    ) : "–"}
                    {g.type === 3 && <span className="note">Postseason</span>}
                  </td>
                  {groups.map((gr) => gr.cols.map((c, i) => (
                    <td key={`${gr.key}-${c.key}`} className={`num${i === 0 && groups.length > 1 ? " group-start" : ""}`}>
                      {gr.on(g) ? c.show(g) : "–"}
                    </td>
                  )))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {log.length > LOG_PAGE && (
          <button type="button" className="btn" onClick={() => setAll(!all)}>
            {all ? "Show fewer" : `Show all ${log.length} games`}
          </button>
        )}
      </div>
    </>
  );
}

/** Season-by-season lines, batting and pitching, regular season or postseason. */
function Seasons({ p, pitcherFirst }: { p: PlayerFile; pitcherFirst: boolean }) {
  const hasRegular = [...p.batting, ...p.pitching].some((l) => l.type === 2);
  const hasPost = [...p.batting, ...p.pitching].some((l) => l.type === 3);
  const [phase, setPhase] = useState<"regular" | "post">(hasRegular ? "regular" : "post");
  const post = phase === "post" && hasPost;
  const type = post ? 3 : 2;
  const tables: [Category, Line[]][] = [
    [BATTING, p.batting.filter((l) => l.type === type)],
    [PITCHING, p.pitching.filter((l) => l.type === type)],
  ];
  if (pitcherFirst) tables.reverse();
  return (
    <div className="section">
      <div className="section-head">
        <h2>Season by season</h2>
        {hasPost && (
          <div className="seg" role="group" aria-label="Regular season or postseason">
            <button type="button" aria-pressed={!post} onClick={() => setPhase("regular")} disabled={!hasRegular}>Regular season</button>
            <button type="button" aria-pressed={post} onClick={() => setPhase("post")}>Postseason</button>
          </div>
        )}
      </div>
      {tables.map(([cat, lines]) => <SeasonTable key={cat.key} cat={cat} lines={lines} post={post} current={p.season} />)}
      <p className="muted small footnote">
        {post ? "Postseason games only." : `Regular season only${hasPost ? "; switch to Postseason above for his postseason games" : ""}.`} Box scores on
        this site cover the seasons it has on file, so a longer career starts there.
      </p>
    </div>
  );
}

function SeasonTable({ cat, lines, post, current }: { cat: Category; lines: Line[]; post: boolean; current: number }) {
  // a pitcher's two at bats a season aren't worth a table
  const shown = cat.key === "batting" ? lines.filter((l) => ((l as SeasonBatting).pa ?? 0) >= 5) : lines;
  if (!shown.length) return null;
  const cols = cat.cols.filter((c) => c.key !== "value" && c.key !== "exp_ip");
  return (
    <>
      <h3>{cat.label}</h3>
      <div className="scroll-x">
        <table className="table compact seasons-table">
          <thead>
            <tr>
              <th className="sticky-0">Season</th>
              <th>Team</th>
              {cols.map((c) => (
                <th key={c.key} className={`num${c.wide ? " wide-only" : ""}`}><ColTip label={c.label} tip={c.tip} /></th>
              ))}
            </tr>
          </thead>
          <tbody>
            {shown.map((l) => (
              <tr key={l.season}>
                <td className="sticky-0 nowrap">
                  <Link to={`/players?cat=${cat.key}${l.season !== current ? `&season=${l.season}` : ""}${post ? "&phase=post" : ""}`}
                    title={`Every player's ${l.label} ${cat.label.toLowerCase()}`}>
                    {l.label}
                  </Link>
                </td>
                <td className="nowrap">
                  {l.teams.length === 1 ? (
                    <TeamMark abbr={l.teams[0]} size={18} link />
                  ) : (
                    <span className="team-stack" title={l.teams.join(", ")}>
                      {l.teams.map((t) => <TeamLogo key={t} abbr={t} size={18} alt={t} />)}
                    </span>
                  )}
                </td>
                {cols.map((c) => <td key={c.key} className={`num${c.wide ? " wide-only" : ""}`}>{c.show(l as Totals)}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  );
}
