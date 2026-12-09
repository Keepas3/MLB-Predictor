import { useState, type ReactNode } from "react";
import type { RosterRow } from "../api";
import { sameWord } from "../format";
import { ColTip, StatusPill } from "./bits";
import { PlayerName, positionName } from "./players";

type SortKey = "jersey" | "name" | "pos" | "hands" | "age" | "height" | "weight" | "experience" | "status";

const UNITS = ["Pitchers", "Catchers", "Infielders", "Outfielders", "Designated Hitter"];

/** Positions in the order a lineup card reads. */
const POS_ORDER = ["SP", "RP", "P", "C", "1B", "2B", "3B", "SS", "IF", "LF", "CF", "RF", "OF", "DH", "UT"];

/** Order of the injury report's words, most serious first; not on the report comes last. */
const STATUS_ORDER = ["Out", "Suspension", "Restricted", "Day-To-Day", "Paternity", "Bereavement"];

/** Inches from ESPN's "6' 2\"". */
const inches = (h: string | null) => {
  const m = /(\d+)'\s*(\d+)/.exec(h ?? "");
  return m ? Number(m[1]) * 12 + Number(m[2]) : null;
};
const pounds = (w: string | null) => {
  const m = /(\d+)/.exec(w ?? "");
  return m ? Number(m[1]) : null;
};
const hands = (p: RosterRow) => (p.bats || p.throws ? `${p.bats ?? "?"}/${p.throws ?? "?"}` : "");

/** A team's roster, group by group (pitchers, catchers, infielders, outfielders), each sortable by any column. */
export function RosterTable({ roster }: { roster: RosterRow[] }) {
  const [sort, setSort] = useState<SortKey>("pos");
  const [asc, setAsc] = useState(true);
  const value = (p: RosterRow): number | string | null => {
    switch (sort) {
      case "jersey": return p.jersey && /^\d+$/.test(p.jersey) ? Number(p.jersey) : null;
      case "name": return p.name;
      case "pos": {
        const i = POS_ORDER.indexOf(p.pos ?? "");
        return i < 0 ? POS_ORDER.length : i;
      }
      case "hands": return hands(p) || null;
      case "age": return p.age;
      case "height": return inches(p.height);
      case "weight": return pounds(p.weight);
      case "experience": return p.experience;
      case "status": return p.status ? (STATUS_ORDER.indexOf(p.status) + 1 || STATUS_ORDER.length + 1) : null;
    }
  };
  const order = (a: RosterRow, b: RosterRow) => {
    const va = value(a), vb = value(b);
    // no value for this column: last, either way
    if (va === null) return vb === null ? 0 : 1;
    if (vb === null) return -1;
    const c = typeof va === "string" ? va.localeCompare(String(vb)) : va - (vb as number);
    return (asc ? c : -c) || Number(a.jersey ?? 999) - Number(b.jersey ?? 999);
  };
  // text columns, positions and the injury report read best A to Z / worst first; numbers, highest first
  const firstAsc = (k: SortKey) => ["name", "pos", "hands", "status", "jersey"].includes(k);
  const sortBy = (k: SortKey) => {
    if (k === sort) setAsc(!asc);
    else {
      setSort(k);
      setAsc(firstAsc(k));
    }
  };
  const arrow = (k: SortKey) => (k === sort ? <span className="sort-arrow" aria-hidden>{asc ? "▲" : "▼"}</span> : null);
  const head = (k: SortKey, label: string, tip: ReactNode, className = "") => (
    <th className={className} aria-sort={k === sort ? (asc ? "ascending" : "descending") : undefined}>
      <ColTip label={<>{className.includes("num") ? arrow(k) : null}{label}{className.includes("num") ? null : arrow(k)}</>} tip={tip} onClick={() => sortBy(k)} />
    </th>
  );
  const units = UNITS.map((u) => ({ key: u, title: u, players: roster.filter((p) => p.unit === u) }))
    .concat([{ key: "other", title: "Other", players: roster.filter((p) => !UNITS.includes(p.unit ?? "")) }])
    .filter((u) => u.players.length > 0);

  return (
    <>
      {units.map((u) => (
        <div className="roster-unit" key={u.key}>
          <h3>{u.title} <span className="muted small">{u.players.length}</span></h3>
          <div className="scroll-x">
            <table className="table compact players-table roster-table">
              <thead>
                <tr>
                  {head("jersey", "#", "Jersey number.", "num sticky-1")}
                  {head("name", "Player", "Sort by name. A name opens his page: stats, game log, every season.", "sticky-2")}
                  {head("pos", "Pos", "Position: SP starting pitcher, RP relief pitcher, C catcher, 1B to SS the infield, LF CF RF the outfield, DH designated hitter.")}
                  {head("hands", "B/T", "Bats / throws: L left, R right, S switch hitter (bats both ways).")}
                  {head("age", "Age", "Age in years.", "num")}
                  {head("height", "Ht", "Height.", "num wide-only")}
                  {head("weight", "Wt", "Weight.", "num wide-only")}
                  {head("experience", "Exp", "Seasons in the majors before this one (0: a rookie).", "num")}
                  {head("status", "Status", "Today's injury report, most serious first when sorted. Blank: not on the report.")}
                </tr>
              </thead>
              <tbody>
                {[...u.players].sort(order).map((p) => (
                  <tr key={p.id}>
                    <td className="num muted sticky-1">{p.jersey ?? ""}</td>
                    <td className="sticky-2 nowrap"><PlayerName id={p.id} name={p.name} /></td>
                    <td title={positionName(p.pos) ?? undefined}>{p.pos ?? ""}</td>
                    <td className="muted">{hands(p)}</td>
                    <td className="num">{p.age ?? ""}</td>
                    <td className="num wide-only nowrap">{p.height ?? ""}</td>
                    <td className="num wide-only nowrap">{p.weight?.replace(" lbs", "") ?? ""}</td>
                    <td className="num">{p.experience === 0 ? "R" : p.experience ?? ""}</td>
                    <td className="nowrap">
                      <StatusPill status={p.status} />{" "}
                      <span className="muted small">{sameWord(p.injury, p.status) ? "" : p.injury ?? ""}</span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}
      {roster.length === 0 && <p className="muted">The roster isn't available right now.</p>}
      <p className="muted small footnote">Tap a column to sort by it; hover or tap its name for what it means. Exp R: a rookie. Roster from ESPN.</p>
    </>
  );
}
