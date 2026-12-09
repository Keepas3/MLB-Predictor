/** The sibling forecasters, for the sport menu in the top bar. The links are absolute, so
 * they work from a local dev server too. When a new sport's site goes live, add it here (and on
 * the hub page, https://keepas3.github.io/). */
export const HUB_URL = "https://keepas3.github.io/";

export const THIS_SPORT = "mlb";

export const SPORTS: { key: string; label: string; name: string; url: string }[] = [
  { key: "nba", label: "NBA", name: "NBA Forecaster", url: "https://keepas3.github.io/NBA-Predictor/" },
  { key: "nfl", label: "NFL", name: "NFL Forecaster", url: "https://keepas3.github.io/NFL-Predictor/" },
  { key: "mlb", label: "MLB", name: "MLB Forecaster", url: "https://keepas3.github.io/MLB-Predictor/" },
];

/** What the sport menu shows: the hub first (labelled "My Hub"), then each sport with this one
 * marked; the button carries this sport's name. The current sport links to this site's own home. */
export function sportMenu(thisSport: string = THIS_SPORT) {
  return {
    button: SPORTS.find((s) => s.key === thisSport)?.label ?? "Sports",
    hub: { label: "Home", detail: "My Hub", url: HUB_URL },
    sports: SPORTS.map((s) => ({ ...s, current: s.key === thisSport })),
  };
}
