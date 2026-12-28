import { describe, expect, it } from "vitest";

import { drawBoard, shortName, teamList, toCsv } from "../src/host/exports";
import { HOST_KEY, parseDraft, readDraft, writeDraft } from "../src/host/keep";
import {
  clockWords,
  columnOf,
  DEFAULT_LINEUP,
  type Draft,
  enter,
  newDraft,
  onClock,
  ownerOf,
  pause,
  pickAt,
  pickLabel,
  type Player,
  queue,
  remove,
  type Setup,
  skip,
  takenAt,
  totalPicks,
  trade,
  undo,
} from "../src/host/model";
import {
  byHand,
  fromSleeper,
  keptPlayers,
  loadPlayers,
  plain,
  PLAYERS_KEY,
  search,
} from "../src/host/players";

const setup = (teams: number, rounds: number, more: Partial<Setup> = {}): Setup => ({
  teams: Array.from({ length: teams }, (_, at) => `Team ${at + 1}`),
  rounds,
  snake: true,
  lineup: DEFAULT_LINEUP,
  seconds: 90,
  ...more,
});

const player = (n: number, position = "RB"): Player => ({
  id: String(n),
  name: `Player Number${n}`,
  position,
  team: "CHI",
});

function store(): {
  data: Map<string, string>;
  getItem(k: string): string | null;
  setItem(k: string, v: string): void;
} {
  const data = new Map<string, string>();
  return { data, getItem: (k) => data.get(k) ?? null, setItem: (k, v) => void data.set(k, v) };
}

/** Drafts every pick on the clock until there is none. */
function fill(draft: Draft): Draft {
  let now = draft;
  for (let n = onClock(now), at = 1; n !== null; n = onClock(now), at += 1) {
    now = enter(now, n, player(at), false, 0);
  }
  return now;
}

describe("the order", () => {
  it("turns round every other round in a snake, and not otherwise", () => {
    const snake = setup(4, 3);
    expect([1, 4, 5, 8, 9].map((n) => columnOf(snake, n))).toEqual([0, 3, 3, 0, 0]);
    const same = setup(4, 3, { snake: false });
    expect([4, 5, 8].map((n) => columnOf(same, n))).toEqual([3, 0, 3]);
    expect(pickAt(snake, 2, 0)).toBe(8);
    expect(pickLabel(snake, 5)).toBe("2.01");
  });

  it("fills the largest and smallest boards, each square once", () => {
    for (const teams of [4, 32]) {
      const made = setup(teams, 30);
      const done = fill(newDraft(made, 0));
      expect(Object.keys(done.picks)).toHaveLength(totalPicks(made));
      const cells = new Set<number>();
      for (let round = 1; round <= 30; round += 1) {
        for (let column = 0; column < teams; column += 1) cells.add(pickAt(made, round, column));
      }
      expect(cells.size).toBe(teams * 30);
    }
  });

  it("brings a skipped pick back after the rest", () => {
    let draft = skip(newDraft(setup(4, 1), 0), 0);
    expect(queue(draft, 4)).toEqual([2, 3, 4, 1]);
    draft = skip(draft, 0);
    expect(queue(draft, 4)).toEqual([3, 4, 1, 2]);
    draft = enter(enter(draft, 3, player(1), false, 0), 4, player(2), false, 0);
    expect(onClock(draft)).toBe(1);
    draft = enter(draft, 1, player(3), false, 0);
    expect(draft.skipped).toEqual([2]);
    expect(onClock(draft)).toBe(2);
  });
});

describe("picks", () => {
  it("undoes drafted picks in turn, leaving kept ones", () => {
    let draft = enter(newDraft(setup(4, 2), 0), 3, player(9), true, 0);
    draft = enter(draft, 1, player(1), false, 0);
    draft = enter(draft, 2, player(2), false, 0);
    expect(onClock(draft)).toBe(4);
    draft = undo(undo(draft, 0), 0);
    expect(Object.keys(draft.picks)).toEqual(["3"]);
    expect(undo(draft, 0)).toBe(draft);
  });

  it("knows who has a player, and lets a change keep the same one", () => {
    const draft = enter(newDraft(setup(4, 2), 0), 2, player(1), false, 0);
    expect(takenAt(draft, "1")).toBe(2);
    expect(takenAt(draft, "1", 2)).toBeNull();
    expect(takenAt(remove(draft, 2, 0), "1")).toBeNull();
  });

  it("gives a traded pick to its new owner", () => {
    const draft = trade(newDraft(setup(4, 1), 0), 1, 3, 0);
    expect(ownerOf(draft, 1)).toBe(3);
    expect(trade(draft, 1, 0, 0).owners).toEqual({});
  });
});

describe("the clock", () => {
  it("counts from each new pick, holds while paused and goes on after", () => {
    let draft = newDraft(setup(4, 2), 1000);
    expect(clockWords(draft.clock, 1000)).toBe("1:30");
    draft = pause(draft, 31_000);
    expect(clockWords(draft.clock, 900_000)).toBe("1:00");
    draft = enter(draft, 1, player(1), false, 40_000);
    expect(draft.clock).toEqual({ endsAt: null, left: 90_000 });
    draft = pause(draft, 50_000);
    expect(clockWords(draft.clock, 200_000)).toBe("0:00");
    // A change to an earlier pick leaves the running count alone.
    expect(enter(draft, 1, player(2), false, 70_000).clock).toEqual(draft.clock);
  });

  it("is absent with no clock and once the draft is done", () => {
    expect(clockWords(newDraft(setup(4, 1, { seconds: 0 }), 0).clock, 0)).toBeNull();
    expect(clockWords(fill(newDraft(setup(4, 1), 0)).clock, 0)).toBeNull();
  });
});

describe("keeping", () => {
  it("reads back what it wrote", () => {
    const kept = store();
    const draft = trade(skip(enter(newDraft(setup(4, 3), 0), 1, player(1), false, 0), 0), 6, 0, 0);
    expect(writeDraft(kept, draft)).toBe(true);
    expect(readDraft(kept)).toEqual(draft);
    writeDraft(kept, null);
    expect(kept.data.get(HOST_KEY)).toBe("null");
    expect(readDraft(kept)).toBeNull();
  });

  it("says so when the browser won't keep it", () => {
    const full = {
      getItem: () => null,
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(writeDraft(full, newDraft(setup(4, 1), 0))).toBe(false);
  });

  it("refuses what isn't a draft and drops only the damaged parts", () => {
    for (const junk of [null, "", "nonsense", "[]", '{"setup":{"teams":["a"]}}']) {
      expect(parseDraft(junk)).toBeNull();
    }
    const found = parseDraft(
      JSON.stringify({
        setup: { teams: ["a", "b", "c", ""], rounds: 900, seconds: -5 },
        picks: { 1: { player: player(1) }, 2: { player: {} } },
        owners: { 1: 2, 2: 40 },
        skipped: ["x", 3],
      }),
    );
    expect(found?.setup).toMatchObject({ rounds: 30, seconds: 0, snake: true });
    expect(found?.setup.teams[3]).toBe("Team 4");
    expect(Object.keys(found?.picks ?? {})).toEqual(["1"]);
    expect(found?.owners).toEqual({ 1: 2 });
    expect(found?.skipped).toEqual([3]);
  });
});

const SLEEPER = {
  "1": {
    active: true,
    position: "WR",
    team: "CIN",
    first_name: "Ja'Marr",
    last_name: "Chase",
    search_rank: 3,
  },
  "2": {
    active: true,
    position: "RB",
    team: "CIN",
    first_name: "Chase",
    last_name: "Brown",
    search_rank: 20,
  },
  "3": { active: true, position: "OL", team: "CIN", first_name: "A", last_name: "Blocker" },
  "4": { active: false, position: "QB", team: "CIN", first_name: "Old", last_name: "Passer" },
  "5": {
    active: true,
    position: "RB",
    team: null,
    first_name: "Free",
    last_name: "Nobody",
    search_rank: 4000,
  },
  CIN: {
    active: true,
    position: "DEF",
    team: "CIN",
    first_name: "Cincinnati",
    last_name: "Bengals",
  },
};

const answer = (body: unknown) => () =>
  Promise.resolve({ ok: true, json: () => Promise.resolve(body) });
const offline = () => Promise.reject(new Error("offline"));

describe("the player list", () => {
  it("keeps the drafted positions' players, best known first", () => {
    expect(fromSleeper(SLEEPER).map((p) => p.name)).toEqual([
      "Ja'Marr Chase",
      "Chase Brown",
      "Cincinnati Bengals",
    ]);
    expect(fromSleeper(null)).toEqual([]);
  });

  it("finds a name from a few letters, a word's start first", () => {
    const list = fromSleeper(SLEEPER);
    expect(search(list, "cha").map((p) => p.id)).toEqual(["1", "2"]);
    expect(search(list, "jamarr").map((p) => p.id)).toEqual(["1"]);
    expect(search(list, "eng").map((p) => p.id)).toEqual(["CIN"]);
    expect(search(list, "c")).toEqual([]);
    expect(plain("Amon-Ra St. Brown")).toBe("amonra st brown");
    expect(byHand(" New Guy ", "RB")).toMatchObject({ id: "own:new guy", name: "New Guy" });
  });

  it("is read once a day, and the kept one serves without a connection", async () => {
    const kept = store();
    expect(await loadPlayers(offline, kept, 0)).toEqual([]);
    expect(await loadPlayers(answer(SLEEPER), kept, 0)).toHaveLength(3);
    expect(await loadPlayers(offline, kept, 1000)).toHaveLength(3);
    expect(await loadPlayers(offline, kept, 3 * 86_400_000)).toHaveLength(3);
    expect(await loadPlayers(answer({}), kept, 3 * 86_400_000)).toHaveLength(3);
    kept.setItem(PLAYERS_KEY, "junk");
    expect(keptPlayers(kept).players).toEqual([]);
  });
});

describe("what is taken away", () => {
  it("writes a spreadsheet no cell of which runs as a sum", () => {
    const made = setup(4, 1, { teams: ['=HYPERLINK("x")', "B", "C", "D"] });
    const csv = toCsv(enter(newDraft(made, 0), 1, player(1), true, 0));
    expect(csv.split("\r\n")[1]).toBe(
      `"1.01","1","'=HYPERLINK(""x"")","Player Number1","RB","CHI","yes"`,
    );
    expect(csv.split("\r\n")).toHaveLength(6);
  });

  it("seats a team's players in its spots, then the bench", () => {
    let draft = newDraft(setup(4, 8, { snake: false, lineup: { ...DEFAULT_LINEUP, BN: 1 } }), 0);
    for (let at = 0; at < 4; at += 1) draft = enter(draft, at * 4 + 1, player(at), false, 0);
    draft = enter(draft, 17, player(8, "LB"), false, 0);
    draft = enter(draft, 21, player(9, "RB"), false, 0);
    const seats = teamList(draft, 0);
    expect(seats.filter((s) => s.entry !== null).map((s) => s.spot)).toEqual([
      "RB",
      "RB",
      "FLEX",
      "BN",
      "BN",
      "BN",
    ]);
  });

  it("draws the board", () => {
    const written: string[] = [];
    const pen = {
      fillRect: () => 0,
      strokeRect: () => 0,
      fillText: (w: string) => written.push(w),
    };
    const canvas = {
      width: 0,
      height: 0,
      getContext: () => pen as unknown as CanvasRenderingContext2D,
    };
    const draft = trade(enter(newDraft(setup(4, 2), 0), 1, player(1), false, 0), 2, 3, 0);
    expect(drawBoard(draft.setup, draft, canvas)).toBe(true);
    expect([canvas.width, canvas.height]).toEqual([600, 144]);
    expect(written).toContain("P. Number1");
    expect(written).toContain("1.02 Team 4");
    expect(drawBoard(draft.setup, draft, { ...canvas, getContext: () => null })).toBe(false);
    expect(shortName("Chicago Bears", "DEF")).toBe("Chicago Bears");
  });
});
