import { describe, expect, it } from "vitest";
import { halfInning, mergeLive, ordinal, parseScoreboard, parseSummary, pollInterval } from "./live";
import {
  dayLabel, etDate, marginWords, minus, normCdf, parkPct, parseStreak, rate3, recordText, runLine, sameWord, shiftDate, signed, weekdayOrDate, winPct,
} from "./format";
import { finalLabel } from "./components/seasons";
import type { GameSummary } from "./api";

const scoreboard = {
  events: [
    {
      id: "1",
      competitions: [
        {
          status: { period: 5, type: { state: "in", shortDetail: "Top 5th" } },
          competitors: [
            { homeAway: "home", score: "3", team: { abbreviation: "NYY" } },
            { homeAway: "away", score: "2", team: { abbreviation: "BOS" } },
          ],
          situation: {
            balls: 2, strikes: 1, outs: 1, onFirst: true, onSecond: false, onThird: true,
            batter: { athlete: { shortName: "R. Devers" } }, pitcher: { athlete: { shortName: "G. Cole" } },
          },
        },
      ],
    },
    {
      id: "2",
      competitions: [
        {
          status: { type: { state: "pre", shortDetail: "7:05 PM" } },
          competitors: [
            { homeAway: "home", score: "0", team: { abbreviation: "CHC" } },
            { homeAway: "away", score: "0", team: { abbreviation: "STL" } },
          ],
        },
      ],
    },
  ],
};

const game = (over: Partial<GameSummary>): GameSummary => ({
  id: "1", date: "2026-07-03", tip: "2026-07-03T23:05:00+00:00", state: "pre", detail: null, home: "NYY", away: "BOS",
  home_pts: null, away_pts: null, neutral: false, label: null, lock: null, ...over,
});

describe("ESPN scoreboard", () => {
  it("parses live and upcoming games, with the bases and the count", () => {
    const live = parseScoreboard(scoreboard);
    expect(live.get("1")).toMatchObject({ state: "in", homeScore: 3, awayScore: 2, home: "NYY", detail: "Top 5th", period: 5 });
    expect(live.get("1")!.situation).toEqual({
      balls: 2, strikes: 1, outs: 1, onFirst: true, onSecond: false, onThird: true, batter: "R. Devers", pitcher: "G. Cole",
    });
    expect(live.get("2")).toMatchObject({ state: "pre", homeScore: null, situation: null });
  });

  it("merges live scores over exported data", () => {
    const merged = mergeLive(game({}), parseScoreboard(scoreboard).get("1"));
    expect(merged).toMatchObject({ state: "in", home_pts: 3, away_pts: 2, detail: "Top 5th" });
    expect(mergeLive(game({}), undefined).state).toBe("pre");
  });
});

describe("postponed games", () => {
  const data = {
    events: [
      {
        id: "9",
        competitions: [{
          status: { type: { name: "STATUS_POSTPONED", state: "post", completed: false, shortDetail: "Postponed" } },
          competitors: [
            { homeAway: "home", score: "0", team: { abbreviation: "BOS" } },
            { homeAway: "away", score: "0", team: { abbreviation: "TB" } },
          ],
        }],
      },
      {
        id: "10",
        competitions: [{
          status: { type: { name: "STATUS_SUSPENDED", state: "in", shortDetail: "Suspended" } },
          competitors: [
            { homeAway: "home", score: "4", team: { abbreviation: "SF" } },
            { homeAway: "away", score: "4", team: { abbreviation: "LAD" } },
          ],
        }],
      },
    ],
  };
  it("carry no 0-0 score", () => {
    const live = parseScoreboard(data).get("9")!;
    expect(live.postponed).toBe(true);
    expect(live.homeScore).toBeNull();
    const merged = mergeLive(game({ id: "9", home_pts: 0, away_pts: 0 }), live);
    expect(merged.postponed).toBe(true);
    expect(merged.home_pts).toBeNull();
    expect(merged.away_pts).toBeNull();
  });
  it("include suspended games, which stop being live", () => {
    const live = parseScoreboard(data).get("10")!;
    expect(live).toMatchObject({ postponed: true, state: "post", homeScore: null });
  });
  it("stop the near-first-pitch polling once first pitch is hours past (a rain delay can run long)", () => {
    const tip = Date.parse("2026-07-03T23:05:00Z");
    expect(pollInterval([game({})], undefined, tip + 60 * 60_000)).toBe(60_000);
    expect(pollInterval([game({})], undefined, tip + 5 * 60 * 60_000)).toBe(false);
  });
});

describe("polling", () => {
  const tip = Date.parse("2026-07-03T23:05:00Z");
  it("is fast while a game is live", () => {
    expect(pollInterval([game({ state: "in" })], undefined, tip)).toBe(15_000);
    expect(pollInterval([game({})], parseScoreboard(scoreboard), tip - 3 * 3600_000)).toBe(15_000);
  });
  it("is slow near first pitch and off otherwise", () => {
    expect(pollInterval([game({})], undefined, tip - 20 * 60_000)).toBe(60_000);
    expect(pollInterval([game({})], undefined, tip - 3 * 3600_000)).toBe(false);
    expect(pollInterval([game({ state: "post" })], undefined, tip)).toBe(false);
  });
});

// a trimmed copy of ESPN's summary for a finished nine-inning game (the home team didn't bat in the 9th)
const summary = {
  header: {
    competitions: [{
      status: {
        type: { state: "post", shortDetail: "Final" },
        featuredAthletes: [
          { name: "winningPitcher", athlete: { displayName: "Jacob Misiorowski", record: "2-0" } },
          { name: "losingPitcher", athlete: { displayName: "Drew Rasmussen", record: "2-1" } },
          { name: "savingPitcher", athlete: { displayName: "Trevor Megill", saves: "4" } },
        ],
      },
      competitors: [
        {
          id: "30", homeAway: "home", score: "1", hits: 4, errors: 0, team: { abbreviation: "TB" },
          linescores: [0, 0, 0, 0, 1, 0, 0, 0].map((r) => ({ displayValue: String(r) })),
        },
        {
          id: "8", homeAway: "away", score: "4", hits: 8, errors: 2, team: { abbreviation: "MIL" },
          linescores: [0, 1, 0, 0, 1, 1, 0, 1, 0].map((r) => ({ displayValue: String(r) })),
        },
      ],
    }],
  },
  plays: [
    { id: "a", period: { type: "Top", number: 1 }, text: "Chourio struck out swinging.", scoringPlay: false, awayScore: 0, homeScore: 0 },
    { id: "b", period: { type: "Top", number: 2 }, text: "Pratt singled to center, Turang scored.", scoringPlay: true, awayScore: 1, homeScore: 0, team: { id: "30" } },
    { id: "c", period: { type: "Bottom", number: 5 }, text: "Caminero homered to left.", scoringPlay: true, awayScore: 2, homeScore: 1, team: { id: "8" } },
  ],
  winprobability: [
    { playId: "a", homeWinPercentage: 0.52 },
    { playId: "b", homeWinPercentage: 0.44 },
    { playId: "c", homeWinPercentage: 0.4 },
    { playId: "unknown", homeWinPercentage: 0.1 },
  ],
  boxscore: {
    teams: [
      { team: { id: "8", abbreviation: "MIL" }, statistics: [{ name: "batting", stats: [{ name: "hits", displayValue: "8" }] }, { name: "fielding", stats: [{ name: "errors", displayValue: "2" }] }] },
      { team: { id: "30", abbreviation: "TB" }, statistics: [{ name: "batting", stats: [{ name: "hits", displayValue: "4" }] }] },
    ],
    players: [{
      team: { id: "8" },
      statistics: [
        {
          name: "batting", labels: ["H-AB", "AB", "R"], totals: ["8-32", "32", "4"],
          athletes: [
            { athlete: { id: "1", displayName: "Jackson Chourio", position: { abbreviation: "LF" } }, position: { abbreviation: "LF" }, starter: true, batOrder: 1, stats: ["1-4", "4", "0"] },
            { athlete: { id: "2", displayName: "A Sub", position: { abbreviation: "CF" } }, position: { abbreviation: "PH" }, starter: false, batOrder: 1, stats: ["0-1", "1", "0"] },
          ],
        },
        {
          name: "pitching", labels: ["IP", "H"], totals: ["9.0", "4"],
          athletes: [
            { athlete: { id: "3", displayName: "Jacob Misiorowski", position: { abbreviation: "SP" } }, position: { abbreviation: "P" }, starter: true, notes: [{ type: "pitchingDecision", text: "W, 2-0" }], stats: ["5.2", "2"] },
          ],
        },
      ],
    }],
  },
};

describe("summary box score", () => {
  const box = parseSummary(summary)!;
  it("reads the line score with runs, hits and errors, leaving the unplayed bottom of the 9th blank", () => {
    expect(box.innings).toBe(9);
    expect(box.linescore.away).toMatchObject({ r: 4, h: 8, e: 2 });
    expect(box.linescore.home.runs).toHaveLength(8);
    expect(box.linescore.home.runs[4]).toBe(1);
  });
  it("names the winning, losing and saving pitchers", () => {
    expect(box.decisions).toEqual([
      { role: "W", name: "Jacob Misiorowski", record: "2-0" },
      { role: "L", name: "Drew Rasmussen", record: "2-1" },
      { role: "S", name: "Trevor Megill", record: "4" },
    ]);
  });
  it("credits each run to the batting team: the visitors in the top, the home team in the bottom", () => {
    expect(box.scoring.map((s) => [s.half, s.inning, s.team])).toEqual([["Top", 2, "MIL"], ["Bottom", 5, "TB"]]);
  });
  it("places ESPN's win chances by half-inning, dropping points without a play", () => {
    expect(box.winProb.map((w) => Math.floor(w.t))).toEqual([0, 2, 9]);
    expect(box.winProb[2].label).toBe("Bot 5th");
  });
  it("reads lineups and pitching staffs, substitutes and decisions", () => {
    const bat = box.teams.away.batting!;
    expect(bat.players.map((p) => [p.name, p.pos, p.starter])).toEqual([["Jackson Chourio", "LF", true], ["A Sub", "PH", false]]);
    expect(bat.players[0].stats["H-AB"]).toBe("1-4");
    const pit = box.teams.away.pitching!;
    expect(pit.players[0]).toMatchObject({ pos: "SP", note: "W, 2-0" });
    expect(box.teams.away.stats["fielding.errors"]).toBe("2");
    expect(box.teams.home.batting).toBeNull();
  });
  it("numbers innings", () => {
    expect([1, 2, 3, 4, 11, 12, 13, 21, 22].map(ordinal)).toEqual(["1st", "2nd", "3rd", "4th", "11th", "12th", "13th", "21st", "22nd"]);
    expect(halfInning("Top", 1)).toBe(0);
    expect(halfInning("Bottom", 1)).toBe(1);
    expect(halfInning("Top", 10)).toBe(18);
  });
});

describe("format", () => {
  it("uses the Eastern date for 'today'", () => {
    // 03:00 UTC on Jul 4 is still Jul 3 in New York
    expect(etDate(new Date("2026-07-04T03:00:00Z"))).toBe("2026-07-03");
    expect(etDate(new Date("2026-07-04T05:00:00Z"))).toBe("2026-07-04");
  });
  it("shifts dates across month ends", () => {
    expect(shiftDate("2026-06-30", 1)).toBe("2026-07-01");
  });
  it("gives the run line to the favourite, with its chance to win by two", () => {
    expect(runLine("NYY", "BOS", 0.8, 4.4)).toMatchObject({ team: "NYY", label: "NYY −1.5" });
    expect(runLine("NYY", "BOS", -0.3, 4.4).team).toBe("BOS");
    const c = runLine("NYY", "BOS", 1.5, 4.4).chance;
    expect(c).toBeCloseTo(0.5, 6);
    expect(runLine("NYY", "BOS", 0.8, 4.4).chance).toBeLessThan(0.5);
    expect(normCdf(1.96)).toBeCloseTo(0.975, 3);
    expect(marginWords("NYY", "BOS", 0.84)).toBe("NYY by 0.8 runs");
    expect(marginWords("NYY", "BOS", -1.0)).toBe("BOS by 1.0 run");
    expect(marginWords("NYY", "BOS", 0.01)).toMatch(/^Even/);
  });
  it("labels finals by the innings played", () => {
    expect(finalLabel(9, 9)).toBe("Final");
    expect(finalLabel(11, 9)).toBe("Final/11");
    expect(finalLabel(7, 7)).toBe("Final");
    expect(finalLabel(5, 9)).toBe("Final/5");
    expect(finalLabel(null)).toBe("Final");
  });
  it("prints rates and park factors the baseball way", () => {
    expect(rate3(0.2874)).toBe(".287");
    expect(rate3(1.0123)).toBe("1.012");
    expect(rate3(null)).toBe("–");
    expect(parkPct(1.12)).toBe("+12%");
    expect(parkPct(0.95)).toBe("−5%");
  });
  it("never shows a signed zero", () => {
    expect(signed(-0.04)).toBe("0.0");
    expect(signed(0.04)).toBe("0.0");
    expect(signed(-0.4, 0)).toBe("0");
    expect(sameWord("Suspension", "suspension ")).toBe(true);
    expect(sameWord("Knee", "Out")).toBe(false);
  });
  it("signs numbers with a real minus", () => {
    expect(signed(2.345)).toBe("+2.3");
    expect(signed(-1.25)).toBe("−1.3");
  });
});

describe("home page labels", () => {
  it("names nearby days", () => {
    expect(dayLabel("2026-07-03", "2026-07-03")).toBe("Today");
    expect(dayLabel("2026-07-04", "2026-07-03")).toBe("Tomorrow");
    expect(dayLabel("2026-07-02", "2026-07-03")).toBe("Yesterday");
    expect(dayLabel("2026-07-05", "2026-07-03")).toMatch(/Sun/);
  });
  it("uses a weekday only within the coming week", () => {
    expect(weekdayOrDate("2026-07-03", "2026-07-03")).toBe("Today");
    expect(weekdayOrDate("2026-07-04", "2026-07-03")).toBe("Tmrw");
    expect(weekdayOrDate("2026-07-06", "2026-07-03")).toMatch(/^Mon/);
    expect(weekdayOrDate("2026-07-10", "2026-07-03")).toMatch(/Jul/);
  });
  it("prints ESPN minus signs properly", () => {
    expect(minus("-5.2")).toBe("−5.2");
    expect(minus("-")).toBe("–");
    expect(minus("+3.1")).toBe("+3.1");
    expect(minus(null)).toBe("");
  });
});

describe("standings", () => {
  it("shows win percentage as a whole percent", () => {
    expect(winPct("97", "65")).toBe("60%");
    expect(winPct(0, 0)).toBe("–");
    expect(recordText("97", "65")).toBe("97-65");
  });

  it("reads ESPN streaks", () => {
    expect(parseStreak("W3")).toEqual({ result: "W", n: 3 });
    expect(parseStreak("L12")).toEqual({ result: "L", n: 12 });
    expect(parseStreak("")).toBeNull();
    expect(parseStreak("-")).toBeNull();
  });
});
