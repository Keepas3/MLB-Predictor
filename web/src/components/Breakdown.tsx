import { Link } from "react-router";
import type { Forecast, Injury, Lock, StarterForecast, Step } from "../api";
import { handWord, num, sameWord, signed } from "../format";
import { StatusPill, TeamMark } from "./bits";
import { PlayerName } from "./players";

/** "Why": each layer's contribution to the predicted margin, on one diverging scale, with what it adds to the total.
 * Bars right of center favour the home team, left favour the away team. */
export function Breakdown({ steps, home, away, margin, total }: { steps: Step[]; home: string; away: string; margin: number; total: number }) {
  const rows = [...steps, { label: "Prediction", margin, total }];
  const scale = Math.max(1, ...rows.map((r) => Math.abs(r.margin)));
  return (
    <div className="breakdown" role="table" aria-label="How the predicted margin and total are built">
      <div className="breakdown-axis muted small">
        <span />
        <span className="breakdown-ends">
          <span>← <span className="wide-only">favours </span><TeamMark abbr={away} size={16} link /></span>
          <span><span className="wide-only">favours </span><TeamMark abbr={home} size={16} link /> →</span>
        </span>
        <span />
        <span className="breakdown-total" title="Runs this layer adds to the predicted total (both teams together)">Total</span>
      </div>
      {rows.map((r, i) => {
        const last = i === rows.length - 1;
        const w = (Math.abs(r.margin) / scale) * 50;
        const fav = r.margin > 0.005 ? home : r.margin < -0.005 ? away : null;
        return (
          <div className={`breakdown-row ${last ? "total" : ""}`} role="row" key={r.label}>
            <span className="breakdown-label" role="cell">{r.label}</span>
            <span className="breakdown-bar" role="cell" aria-hidden>
              <span className="breakdown-mid" />
              <span
                className={`breakdown-fill ${r.margin >= 0 ? "pos" : "neg"}`}
                style={r.margin >= 0 ? { left: "50%", width: `${w}%` } : { right: "50%", width: `${w}%` }}
              />
            </span>
            <span className="breakdown-value" role="cell">
              {fav ? `${fav} +${Math.abs(r.margin).toFixed(2)}` : "0.00"}
            </span>
            <span className="breakdown-total" role="cell">
              {/* the team-ratings row and the prediction are whole totals; the layers in between add to them */}
              {i === 0 || last ? num(r.total, 1) : Math.abs(r.total) < 0.005 ? "–" : signed(r.total, 2)}
            </span>
          </div>
        );
      })}
    </div>
  );
}

type AnyStarter = Partial<StarterForecast> & { id?: string | null; name?: string | null };

/** Each team's starting pitcher in a forecast or a lock; null for a lock from before the starter layer. */
export function startersOf(f: Forecast | Lock): { home: AnyStarter; away: AnyStarter } | null {
  const s = f.starters;
  return s && (s.home || s.away) ? { home: s.home ?? {}, away: s.away ?? {} } : null;
}

/** "Starting pitchers": who the forecast has on the mound, how good the model thinks he is, and what that does to the score. */
export function Starters({ starters, home, away }: { starters: { home: AnyStarter; away: AnyStarter } | null; home: string; away: string }) {
  if (!starters) return null;
  return (
    <div className="starters">
      <h3>Starting pitchers</h3>
      <ul>
        {([["away", away], ["home", home]] as const).map(([side, abbr]) => {
          const s = starters[side];
          const opp = side === "home" ? away : home;
          return (
            <li key={side}>
              <TeamMark abbr={abbr} size={18} label="none" />{" "}
              {s.known !== false && s.name ? (
                <>
                  <strong><PlayerName id={s.id ?? undefined} name={s.name} /></strong>
                  {s.throws && <span className="muted small"> {handWord(s.throws)}</span>}
                  {s.value != null && (
                    <div className="muted small">
                      <span title="Runs allowed per nine innings compared with an average starter, from his strikeouts, walks and home runs and from the runs he has allowed, recent starts counting most. Negative is better.">
                        {signed(s.value, 2)} runs per 9 vs average
                      </span>
                      {s.rotation != null && <> · rotation {signed(s.rotation, 2)}</>}
                      {s.exp_ip != null && <> · about {num(s.exp_ip, 1)} innings</>}
                      {s.starts != null && <> · {s.starts} start{s.starts === 1 ? "" : "s"} on file</>}
                    </div>
                  )}
                </>
              ) : (
                <span className="muted">Not announced: the forecast assumes {abbr}'s usual rotation</span>
              )}
              {s.runs != null && Math.abs(s.runs) >= 0.005 && (
                <div className="small">
                  {s.runs < 0 ? <>{signed(s.runs, 2)} runs for {opp}</> : <>+{s.runs.toFixed(2)} runs for {opp}</>}
                  <span className="muted"> against the usual rotation</span>
                </div>
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function returnLabel(date: string, gameDate: string): string {
  const d = new Date(`${date.slice(0, 10)}T12:00:00Z`);
  if (Number.isNaN(d.getTime())) return "";
  const sameYear = date.slice(0, 4) === gameDate.slice(0, 4);
  return `back ${d.toLocaleDateString(undefined, { month: "short", day: "numeric", ...(sameYear ? {} : { year: "numeric" }), timeZone: "UTC" })}`;
}

/** Most serious first. */
const STATUS_ORDER = ["Out", "Suspension", "Restricted", "Day-To-Day", "Paternity", "Bereavement"];
const rank = (s: string | null) => {
  const i = STATUS_ORDER.indexOf(s ?? "");
  return i < 0 ? STATUS_ORDER.length : i;
};
/** Starting pitchers first: they move the forecast the most. */
const POS_ORDER = ["SP", "P", "RP", "C", "1B", "2B", "3B", "SS", "LF", "CF", "RF", "OF", "DH"];
const posRank = (p: string | null | undefined) => {
  const i = POS_ORDER.indexOf(p ?? "");
  return i < 0 ? POS_ORDER.length : i;
};

/** One team's injury report: everyone listed, most serious status first, starting pitchers on top. */
export function TeamInjuries({ team, injuries, gameDate }: { team: string; injuries: Injury[]; gameDate: string }) {
  const rows = [...injuries].sort((a, b) => rank(a.status) - rank(b.status) || posRank(a.pos) - posRank(b.pos));
  return (
    <div className="scroll-x">
      <table className="table compact availability">
        <thead>
          <tr>
            <th><TeamMark abbr={team} size={18} label="short" link /></th>
            <th>Pos</th>
            <th>Status</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r, i) => {
            const bits = [r.injury && !sameWord(r.injury, r.status) ? r.injury : null, r.return_date ? returnLabel(r.return_date, gameDate) : null].filter(Boolean);
            return (
              <tr key={r.id ?? i} className={r.pos === "SP" ? "key-row" : ""}>
                <td><PlayerName id={r.id ?? undefined} name={r.name} /></td>
                <td className="muted">{r.pos ?? ""}</td>
                <td>
                  <StatusPill status={r.status} />
                  {bits.length > 0 && <span className="muted small"> {bits.join(", ")}</span>}
                </td>
              </tr>
            );
          })}
          {rows.length === 0 && (
            <tr>
              <td colSpan={3} className="muted small">
                Nobody on <Link to={`/team/${team}`}>{team}</Link>'s injury report.
              </td>
            </tr>
          )}
        </tbody>
      </table>
    </div>
  );
}
