import { describe, expect, it } from "vitest";

import type { PlayoffOdds } from "../src/core/api.gen";
import type { VersusRow } from "../src/league/rivalry";
import { cleanName, fit, WIDTH, MARGIN, type Card } from "../src/share/canvas";
import { rivalryCard, rivalryData, startOpponent } from "../src/share/rivalry-card";
import { seasonResult } from "../src/league/season-result";
import type { RecapInput } from "../src/league/recap-text";
import { seasonCard, seasonData } from "../src/share/season-card";
import { hasChance } from "../src/share/ShareButton";
import { titleCard, titleData } from "../src/share/title-card";
import { fakeContext } from "./share-canvas";

const row = (over: Partial<VersusRow> = {}): VersusRow => ({
  opponent: 2,
  wins: 7,
  losses: 2,
  ties: 0,
  games: 9,
  streak: 1,
  pointsFor: 1000,
  pointsAgainst: 900,
  winShare: 0.78,
  ...over,
});
const NAMES = { "1": "Gridiron Ghosts", "2": "Punt Intended" };
const data = (over: Partial<VersusRow> = {}, leaveOut = false) =>
  rivalryData({ row: row(over), team: 1, names: NAMES, seasons: 3, leaveOut });

const odds = (over: Partial<PlayoffOdds> = {}): PlayoffOdds =>
  ({
    bracket: null,
    inSeason: true,
    mine: 1,
    playoffTeams: 4,
    teamNames: NAMES,
    teams: [
      { team: 1, playoffs: [0.4, 0.62], title: [0.03, 0.2], places: [] },
      { team: 2, playoffs: [0.6, 0.38], title: [0.3, 0.2], places: [] },
    ],
    weeks: [4, 5],
    readAt: "2027-01-03T12:00:00Z",
    swings: [],
    ...over,
  }) as PlayoffOdds;

const bracket = (mine: string, title: number, others: readonly number[] = [0.2, 0.1]) =>
  ({
    round: "semifinals",
    note: null,
    caveats: [],
    teams: [
      { team: 1, title, state: mine, opponent: null, outRound: null },
      ...others.map((t, i) => ({ team: i + 2, title: t, state: "in" })),
    ],
  }) as unknown as PlayoffOdds["bracket"];

describe("the rivalry card's words", () => {
  it("counts wins and games", () => {
    expect(data().headline).toEqual(["7 wins", "in 9 games"]);
    expect(data({ wins: 1, losses: 0, games: 1 }).headline).toEqual(["1 win", "in 1 game"]);
  });

  it("picks the first line that is true", () => {
    expect(data({ streak: 4 }).note).toBe("4 in a row and counting.");
    expect(data({ streak: -3 }).note).toBe("3 losses in a row. My nemesis.");
    expect(data({ wins: 3, losses: 3, games: 6 }).note).toBe(
      "Dead even. Someone has to settle it.",
    );
    expect(data().note).toBe("This one isn't close.");
    expect(data({ wins: 5, losses: 4 }).note).toBe("Regular season games over 3 seasons.");
  });

  it("adds ties to the line", () => {
    expect(data({ ties: 1 }).note).toBe("This one isn't close. And 1 tie.");
    expect(data({ ties: 2 }).note).toContain("And 2 ties.");
  });

  it("names an ESPN team without a name by its number", () => {
    const card = rivalryData({ row: row(), team: 3, names: {}, seasons: 1, leaveOut: false });
    expect([card.mine, card.theirs]).toEqual(["Team 3", "Team 2"]);
  });

  it("leaves the other name out of the picture, the words and the file name", () => {
    const card = rivalryCard({ row: row(), team: 1, names: NAMES, seasons: 3, leaveOut: true });
    const { context, drawn } = fakeContext();
    card.draw(context);
    const all = [card.alt, card.fileName, ...drawn.map((d) => d.text)].join(" ");
    expect(all).toContain("A leaguemate");
    expect(all).not.toContain("Punt");
    expect(card.fileName).toBe("handcuff-rivalry.png");
  });

  it("starts with the favorite victim, else the nemesis, else the most games", () => {
    const victim = row({ opponent: 3, wins: 4, losses: 0, games: 4, winShare: 1 });
    const nemesis = row({ opponent: 4, wins: 0, losses: 3, games: 3, winShare: 0 });
    expect(startOpponent([nemesis, victim])).toBe(3);
    expect(startOpponent([nemesis])).toBe(4);
    expect(startOpponent([row({ wins: 1, losses: 1, games: 2, winShare: 0.5 })])).toBe(2);
    expect(startOpponent([row({ games: 1, wins: 1, losses: 0 })])).toBeNull();
  });
});

describe("the chance and champion cards' words", () => {
  it("shows the playoff chance in the regular season", () => {
    expect(titleData(odds(), 1)).toMatchObject({
      round: "After week 5",
      chance: "62%",
      goal: "to make the playoffs",
      curve: [0.4, 0.62],
      note: null,
    });
  });

  it("shows the title chance in the playoffs, best only when it is", () => {
    expect(titleData(odds({ bracket: bracket("in", 0.7) }), 1)).toMatchObject({
      round: "Semifinals",
      chance: "70%",
      goal: "to win the title",
      note: "The best chance of the 3 teams left",
      curve: [0.03, 0.2, 0.7],
    });
    expect(titleData(odds({ bracket: bracket("in", 0.2) }), 1)).toMatchObject({
      note: "3 teams left",
    });
  });

  it("tells a long shot's story on the champion card", () => {
    const card = titleData(odds({ bracket: bracket("champion", 1) }), 1);
    expect(card).toEqual({
      kind: "champion",
      season: 2026,
      team: "Gridiron Ghosts",
      low: { chance: "3%", week: 4 },
    });
    const favorite = [{ team: 1, playoffs: [1], title: [0.3, 0.6], places: [] }];
    const easy = odds({ teams: favorite, bracket: bracket("champion", 1) });
    expect(titleData(easy, 1)).toMatchObject({ low: null });
  });

  it("writes very small and very large chances in words", () => {
    expect(titleData(odds({ bracket: bracket("in", 0.996) }), 1)).toMatchObject({
      chance: "over 99%",
    });
    expect(titleData(odds({ bracket: bracket("in", 0.007) }), 1)).toMatchObject({
      chance: "under 1%",
    });
  });

  it("has no card for a team that is out, has no chance, or has no odds", () => {
    const none = [
      odds({ bracket: bracket("out", 0) }),
      odds({ bracket: bracket("in", 0.001) }),
      odds({ teams: [{ team: 1, playoffs: [0.001], title: [0], places: [] }] }),
      odds({ inSeason: false }),
      odds({ weeks: [], teams: [] }),
    ];
    for (const one of none) {
      expect(titleData(one, 1)).toBeNull();
      expect(hasChance(one, 1)).toBe(false);
    }
    expect(hasChance(odds(), 1)).toBe(true);
    expect(hasChance(odds({ bracket: bracket("champion", 1) }), 1)).toBe(true);
  });
});

const HARD = [
  "Sixty characters of a very long fantasy team name indeed yes",
  "🏈🔥👨‍👩‍👧 Crêpe Fañtasy 🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆🏆",
  "فريق الأبطال الذي لا يقهر أبدا في هذا الدوري الطويل جدا",
  "W".repeat(60),
];

function inside(card: Card): void {
  const { context, drawn } = fakeContext();
  card.draw(context);
  expect(drawn.length).toBeGreaterThan(3);
  for (const d of drawn) {
    expect(d.left, d.text).toBeGreaterThanOrEqual(MARGIN - 12);
    expect(d.right, d.text).toBeLessThanOrEqual(WIDTH - MARGIN + 12);
  }
}

describe("every card with hard names", () => {
  it.each(HARD)("keeps %s inside the margins", (name) => {
    const names = { "1": name, "2": name };
    inside(rivalryCard({ row: row(), team: 1, names, seasons: 3, leaveOut: false }));
    for (const chance of [0.007, 1]) {
      inside(titleCard(titleData(odds({ teamNames: names, bracket: bracket("in", chance) }), 1)!));
    }
    inside(titleCard(titleData(odds({ teamNames: names }), 1)!));
    for (const team of [1, 2]) {
      const champ = bracket("champion", 1);
      const one = titleData(odds({ teamNames: names, bracket: champ }), team);
      if (one) inside(titleCard(one));
    }
  });

  it("never cuts an emoji in half", () => {
    const { context } = fakeContext();
    const [shown] = fit(context, "👨‍👩‍👧".repeat(30), 64, 44, 300);
    expect(shown.replace(/👨‍👩‍👧/gu, "")).toBe("…");
  });

  it("strips line breaks and direction marks but keeps joined emoji", () => {
    expect(cleanName(" A\u202eB\nC\u200f ")).toBe("AB C");
    expect(cleanName("👨‍👩‍👧")).toBe("👨‍👩‍👧");
  });
});

describe("a long name on the rivalry card", () => {
  it("takes two lines and keeps every word it has room for", () => {
    const names = { "1": "Christian McCaffrey Fan Club", "2": "Punt Intended" };
    const { context, drawn } = fakeContext();
    rivalryCard({ row: row(), team: 1, names, seasons: 3, leaveOut: false }).draw(context);
    const all = drawn.map((d) => d.text).join(" ");
    expect(all).toContain("Christian");
    expect(all).toContain("McCaffrey Fan Club");
  });
});

const OTHERS = ["Zebra Rivals", "Yak Attack", "Xenon United"];
const seasonInput = (over: Partial<RecapInput> = {}, mine = "Gridiron Ghosts"): RecapInput => ({
  season: 2026,
  teamName: (t) => (t === 1 ? mine : OTHERS[t - 2]!),
  records: [
    { team: 1, wins: 11, losses: 3, ties: 0, pointsFor: 1523.44 },
    { team: 2, wins: 5, losses: 9, ties: 0, pointsFor: 1100 },
  ],
  luck: [
    { team: mine, teamNo: 1, wins: 11, expectedWins: 8 },
    { team: OTHERS[0]!, teamNo: 2, wins: 5, expectedWins: 7 },
  ],
  bench: [{ team: mine, teamNo: 1, pointsLeft: 90, winsCost: 2 }],
  draft: [
    { team: mine, teamNo: 1, player: "Gem Back", round: 9, surplus: 80 },
    { team: mine, teamNo: 1, player: "Flop End", round: 1, surplus: -60 },
  ],
  finish: { champion: { team: 2, name: OTHERS[0]! }, mine: null },
  ...over,
});
const champion = seasonInput({ finish: { champion: { team: 1, name: "x" }, mine: null } });
const missed = seasonInput({
  finish: {
    champion: { team: 2, name: OTHERS[0]! },
    mine: { team: 1, name: "Gridiron Ghosts", state: "Missed the playoffs" },
  },
  luck: [],
  draft: [{ team: "Gridiron Ghosts", teamNo: 1, player: "Gem Back", round: 9, surplus: 80 }],
});

function said(input: RecapInput, ticked: readonly string[] = []) {
  const card = seasonCard(seasonData(seasonResult(input, 1)!, new Set(ticked)));
  const { context, drawn } = fakeContext();
  card.draw(context);
  return { card, words: drawn.map((d) => d.text) };
}

describe("the season card's words", () => {
  it("heads a champion's card with the title, the record and awards below", () => {
    const { card, words } = said(champion);
    expect(words).toEqual(
      expect.arrayContaining([
        "2026 season",
        "Champions",
        "Regular season: 11-3, 1523.4 points",
        "Draft steal",
      ]),
    );
    expect(card.alt).toContain("Gridiron Ghosts: Champions. Regular season: 11-3, 1523.4 points.");
    expect(card.fileName).toBe("handcuff-season.png");
    expect(card.kind).toBe("season");
  });

  it("says a team missed the playoffs, with its one award", () => {
    const data = seasonData(seasonResult(missed, 1)!, new Set());
    expect(data.headline).toBe("Missed the playoffs");
    expect(data.awards.map((a) => [a.title, a.stat])).toEqual([["Draft steal", "+80.0 pts"]]);
    inside(seasonCard(data));
  });

  it("starts the line under an award with a capital", () => {
    const data = seasonData(seasonResult(champion, 1)!, new Set());
    const lucky = data.awards.find((a) => a.title === "Luckiest team");
    expect(lucky?.detail).toBe("Earned 8.0. More wins than their scores earned.");
  });

  it("leads with the record when there is no finish yet", () => {
    const data = seasonData(seasonResult(seasonInput({ finish: null }), 1)!, new Set());
    expect([data.headline, data.line, data.champion]).toEqual(["11-3", "1523.4 points", false]);
    inside(seasonCard(data));
  });

  it("names no year it was not told", () => {
    const input = seasonInput();
    delete (input as { season?: number }).season;
    expect(said(input).words).toContain("Season recap");
  });

  it("has no unflattering award until it is ticked, and then never drops it", () => {
    const off = said(champion).words.join(" ");
    expect(off).not.toContain("Draft bust");
    expect(off).not.toContain("bench");
    const on = seasonData(seasonResult(champion, 1)!, new Set(["bust", "bench"]));
    expect(on.awards).toHaveLength(3);
    expect(on.awards.map((a) => a.title)).toEqual(
      expect.arrayContaining(["Most bench points wasted", "Draft bust"]),
    );
  });

  it("has no card with only unflattering awards and no finish", () => {
    const input = seasonInput({ finish: null, luck: [], draft: [] });
    expect(seasonResult(input, 1)).toBeNull();
    expect(seasonResult(seasonInput({ finish: null }), 4)).toBeNull();
  });

  it("never names another team, in the picture or its alt text", () => {
    for (const input of [champion, missed, seasonInput(), seasonInput({ finish: null })]) {
      const { card, words } = said(input, ["bench", "bust", "worst-trade"]);
      const all = [card.alt, card.fileName, ...words].join(" ");
      for (const other of OTHERS) expect(all).not.toContain(other.split(" ")[0]);
    }
  });

  it.each(["Thirty Letters Of A Team Name!", "🏈🔥👨‍👩‍👧 Crêpe Fañtasy 🏆🏆", ...HARD])(
    "keeps %s inside the margins",
    (name) => {
      for (const over of [champion, missed, seasonInput({ finish: null })]) {
        const input = { ...over, teamName: () => name };
        inside(seasonCard(seasonData(seasonResult(input, 1)!, new Set(["bust"]))));
      }
    },
  );
});
