import { Link } from "react-router";
import { useMeta } from "../api";
import { num, pct } from "../format";

export function MethodologyPage() {
  const meta = useMeta();
  const m = meta.data;
  const bt = m?.backtest;
  const lw = m?.lock_windows;
  let n = 1;
  return (
    <section className="prose">
      <h1>How the forecasts work</h1>
      <p>
        Every game gets a win probability for each team, a predicted score in runs, the run line and the total. The forecast is built in
        layers, and each game page shows how much each one moved the number.
      </p>

      <h2>{n++}. Team ratings: runs scored and allowed</h2>
      <p>
        Each team gets an offense rating (runs it scores per game more than an average team would, against average pitching in an average
        park) and a defense rating (runs it keeps off the board: pitching and fielding together). They are fitted to every game on file at once,
        so a predicted score is
      </p>
      <p className="formula">home runs = (league average + half of home field + home offense − away defense) × park factor</p>
      <p>
        and the same the other way round. Strength of schedule is built in, because every result is judged against the opponent. Only the
        regulation innings count toward the ratings: extra innings start with a runner on second and say little about how good a team is.
        Recent games count most: a game's weight halves every {m?.half_life_days ?? "–"} days
        {m && m.season_carry < 1 ? <>, and when a new season starts older games keep {pct(m.season_carry)} of their weight</> : null}. Ratings
        are pulled toward average until a team has played enough to earn its number.
      </p>

      <h2>{n++}. Parks</h2>
      <p>
        Some parks give up many more runs than others: thin air in Denver, short fences, big outfields. Each park gets a run factor from the games
        played there by both teams, measured against what the two teams' ratings predicted. Parks change slowly, so their memory is long (a game's
        weight halves every {m?.park_half_life_days ? spanWords(m.park_half_life_days) : "few years"}), and a new or rarely used
        park stays close to average. The factor moves the total far more than the margin, since it lifts both teams.
      </p>

      <h2>{n++}. Starting pitchers</h2>
      <p>
        The starter matters more than anyone else on the field, the way the quarterback does in football. Each starter is rated from his own
        starts, recent ones counting most (half-life {m?.pitcher_half_life_days ?? "–"} days), in two ways: from what he controls (strikeouts,
        walks and home runs, the parts of pitching that repeat) and from the runs he actually allowed. Both are pulled toward average until there
        are enough starts to trust them. The forecast compares the day's starter with his team's usual rotation, which the team rating already
        contains, and counts the difference only for the innings he is expected to pitch:
      </p>
      <p className="formula">runs added = ({num(m?.k_fip ?? null, 2)} × strikeout-walk-homer rating + {num(m?.k_ra ?? null, 2)} × runs-allowed rating − rotation) × expected innings ÷ 9</p>
      <p>
        The two weights were fitted on past seasons. When ESPN hasn't named a probable starter yet, the forecast assumes the usual rotation, and
        the game page says so.
      </p>

      <h2>{n++}. Home field</h2>
      <p>
        One league-wide number, fitted with the ratings: about {m ? num(m.home_field, 2) : "–"} runs a game at the moment. Home teams in baseball
        win only about 53% of the time, the smallest edge of the big leagues. It is switched off at neutral sites, such as the games in Tokyo,
        Seoul, London and Mexico City.
      </p>

      <h2>{n++}. From runs to win chance, run line and total</h2>
      <p>
        The predicted runs give the margin and the total. The win chance treats the real margin as the predicted margin plus noise of about{" "}
        {num(m?.sigma ?? null, 2)} runs, fitted so that over past seasons favourites of each size won about as often as their chances said.
        Baseball is noisy: even a clear favourite rarely gets past 65%. The run line is always 1.5 runs; the chance shown beside it is the
        favourite's chance to win by two or more, from the same curve. Many games are decided by one run, which a smooth curve doesn't fully
        capture, so read the run-line chance as approximate.
      </p>

      <h2>Doubleheaders, postponements and neutral sites</h2>
      <ul>
        <li><b>Doubleheaders.</b> Both games get forecasts. Game 2's start time is often only "after game 1", so its final lock waits until game 1 is over and its starters are known.</li>
        <li><b>Postponements.</b> A postponed, suspended or cancelled game is never graded, even if it was locked. Its makeup is a new game with its own forecast.</li>
        <li><b>Seven-inning games</b> (the 2020 and 2021 doubleheaders) and games shortened by rain count with the innings actually played.</li>
        <li><b>Neutral sites</b> get no home field; their park factor is the venue's own once it has hosted enough games, otherwise average.</li>
      </ul>

      <h2>What isn't in the model yet</h2>
      <ul>
        <li><b>Lineups and injuries.</b> A missing star hitter isn't in the number. The injury report is saved at every lock so a layer could be fitted on it.</li>
        <li><b>The bullpen.</b> Relievers are part of the team's defense rating; a tired bullpen after extra innings isn't modelled.</li>
        <li><b>Weather, platoons and rest.</b> Wind at Wrigley, a lefty starter against a lineup of left-handed hitters and day games after night games will each be added only if they help on past seasons.</li>
      </ul>

      <h2>Locks</h2>
      <p>
        A forecast is locked twice: once within {lw?.early_hours ?? 24} hours of first pitch, and again{" "}
        {lw ? `${lw.final_start_min} to ${lw.final_end_min}` : "60 to 5"} minutes before first pitch, when the starters are confirmed and lineups
        are usually out. The final lock is the one that gets graded; if no run lands in that window, the early lock stands. A game whose start
        time is still a placeholder is never final-locked. Spring-training games are locked too, as a rehearsal, but never counted.
      </p>

      <h2>How good is it?</h2>
      {bt ? (
        <>
          <p>
            The settings were fitted on the {bt.tune_seasons[0]} to {bt.tune_seasons[bt.tune_seasons.length - 1]} seasons and then tested once on{" "}
            {bt.holdout_season} ({bt.games} games). The model never saw that season while it was being built, and each game was predicted only from
            games played before it.
          </p>
          <div className="section scroll-x">
            <table className="table compact">
              <thead>
                <tr>
                  <th />
                  <th className="num">Games</th>
                  <th className="num">Winners</th>
                  <th className="num">Brier</th>
                  <th className="num">Log loss</th>
                  <th className="num wide-only">Margin err.</th>
                  <th className="num wide-only">Total err.</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(bt.variants).map(([k, v]) => (
                  <tr key={k}>
                    <td className="label-col">{v.label ?? k}</td>
                    <td className="num">{v.n ?? ""}</td>
                    <td className="num">{pct(v.accuracy ?? null, 1)}</td>
                    <td className="num">{num(v.brier ?? null, 4)}</td>
                    <td className="num">{num(v.log_loss ?? null, 4)}</td>
                    <td className="num wide-only">{num(v.margin_mae ?? null, 2)}</td>
                    <td className="num wide-only">{num(v.total_mae ?? null, 2)}</td>
                  </tr>
                ))}
                {bt.better_record_accuracy != null && (
                  <tr><td>Team with the better record</td><td /><td className="num">{pct(bt.better_record_accuracy, 1)}</td><td /><td /><td className="wide-only" /><td className="wide-only" /></tr>
                )}
              </tbody>
            </table>
          </div>
          <p className="muted small">
            Brier score and log loss grade the probabilities (lower is better). Margin and total errors are average misses in runs. {bt.caveat}
          </p>
          {bt.starter && (
            <p className="muted small">
              Starter weights fitted on the tuning seasons: {num(bt.starter.k_fip, 2)} on the strikeout-walk-homer rating (95% range{" "}
              {num(bt.starter.k_fip_ci[0], 2)} to {num(bt.starter.k_fip_ci[1], 2)}) and {num(bt.starter.k_ra, 2)} on the runs-allowed rating
              ({num(bt.starter.k_ra_ci[0], 2)} to {num(bt.starter.k_ra_ci[1], 2)}).
            </p>
          )}
        </>
      ) : (
        <p className="muted">Backtest results appear here once published.</p>
      )}
      <p>
        Live results, once the season is on, are on the <Link to="/track-record">track record</Link> page.
      </p>

      <h2>Data and honesty</h2>
      <ul>
        <li>Scores, box scores, probable pitchers, injuries, standings and benchmarks come from ESPN's public site data. Live scores load straight from ESPN in your browser.</li>
        <li>Forecasts are locked before first pitch and committed to a public repository, so lock times can be checked. The Track Record page grades only locked forecasts, never ones recomputed after the fact.</li>
        <li>This is a statistics project, not betting advice. It is not affiliated with Major League Baseball, its teams or ESPN; team names are used only to identify the games.</li>
      </ul>
      {m && <p className="muted small">Model version {m.model_version}. Data updated {new Date(m.generated_at).toLocaleString()}.</p>}
    </section>
  );
}

/** A half-life in days as plain words: months below two years, then years. */
function spanWords(days: number): string {
  if (days < 730) return `${Math.round(days / 30.4)} months`;
  return `${Math.round(days / 365)} years`;
}
