import { useSearchParams } from "react-router";
import type { GameSummary, PastGame, SeasonInfo } from "../api";
import { useSeasons } from "../api";

/** The `?season=` in the address, when it names a finished season on file; null means this season. */
export function useSeasonParam() {
  const seasons = useSeasons();
  const [params, setParams] = useSearchParams();
  const current = seasons.data?.current ?? null;
  const asked = Number(params.get("season"));
  const info = seasons.data?.seasons.find((s) => s.season === asked && s.season !== current) ?? null;
  const setSeason = (season: number) => {
    const next = new URLSearchParams(params);
    if (season === current) next.delete("season");
    else next.set("season", String(season));
    setParams(next, { replace: true });
  };
  return { past: info, current, seasons: seasons.data?.seasons ?? [], setSeason, loading: seasons.isLoading };
}

/** A season dropdown: this season first, then each finished season on file. */
export function SeasonSelect({ value, seasons, current, onChange, label = "Season" }: {
  value: number | null;
  seasons: SeasonInfo[];
  current: number | null;
  onChange: (season: number) => void;
  label?: string;
}) {
  if (!seasons.length) return null;
  return (
    <select className="season-select" aria-label={label} value={value ?? current ?? ""} onChange={(e) => onChange(Number(e.target.value))}>
      {seasons.map((s) => (
        <option key={s.season} value={s.season}>
          {s.label}{s.season === current ? " (now)" : ""}
        </option>
      ))}
    </select>
  );
}

/** A finished season's game page (the box score comes from ESPN). */
export const pastGameLink = (id: string, season: number) => `/game/${id}?season=${season}`;

export function gameTypeLabel(type: number): string | null {
  return type === 3 ? "Postseason" : null;
}

/** "Final", or ESPN's "Final/10" after ten innings and "Final/7" for a game shorter than scheduled. */
export function finalLabel(innings: number | null, sched: number | null = 9): string {
  return innings && innings !== (sched ?? 9) ? `Final/${innings}` : "Final";
}

/** A past game in the shape the game cards use. */
export function pastSummary(g: PastGame): GameSummary {
  return {
    id: g.id,
    date: g.date,
    tip: g.tip ?? null,
    state: "post",
    detail: finalLabel(g.innings, g.sched),
    home: g.home,
    away: g.away,
    home_pts: g.home_pts,
    away_pts: g.away_pts,
    innings: g.innings,
    neutral: false,
    type: g.type,
    label: g.label ?? (g.type === 3 ? "Postseason" : null),
    lock: null,
    has_page: true,
  };
}

/** The season a date falls in, if any (dates between November and March fall in none). */
export function seasonOf(date: string, seasons: SeasonInfo[]): SeasonInfo | null {
  return seasons.find((s) => date >= s.first && date <= s.last) ?? null;
}
