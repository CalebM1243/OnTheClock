/** The team names page (#2235): the list itself, the patterns, and the page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  ESPN_PART_MAX,
  namesFor,
  namesForTyped,
  page,
  SHOWN,
  SLEEPER_MAX,
  surnameOf,
  tooLong,
  withName,
} from "../src/teamnames/ideas";
import { PLAYERS_LATER } from "../src/league/before-start";
import { KEPT_KEY, loadKept, toggleKept } from "../src/teamnames/kept";
import { PATTERNS, PLAYER_NAMES, THEMES } from "../src/teamnames/names";
import { COPIED, NOT_COPIED, TeamNamesPage } from "../src/teamnames/TeamNamesPage";
afterEach(cleanup);

function memoryStore() {
  const kept = new Map<string, string>();
  return {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
}

/** Words that never appear in a name: bodies, race, faith, sex, crime, injuries, troubles.
 * Matched as whole words or their plurals. */
const NEVER = [
  "butt",
  "ass",
  "boob",
  "breast",
  "fat",
  "skinny",
  "ugly body",
  "naked",
  "nude",
  "bare",
  "black",
  "white trash",
  "god",
  "jesus",
  "pray",
  "church",
  "bible",
  "judge not",
  "sin",
  "sex",
  "sexy",
  "lap dance",
  "lap dancer",
  "strip",
  "kiss my",
  "hooker",
  "stripper",
  "crime",
  "jail",
  "prison",
  "arrest",
  "felon",
  "murder",
  "kill",
  "gun",
  "shoot",
  "drug",
  "weed",
  "drunk",
  "beer",
  "injury",
  "injured",
  "acl",
  "torn",
  "concussion",
  "suspended",
  "suspension",
  "divorce",
  "dead",
  "death",
  "die",
  "suicide",
];

const every = (): string[] => [
  ...PLAYER_NAMES.flatMap(([, names]) => names),
  ...THEMES.flatMap(([, names]) => names),
];

describe("the list", () => {
  it("is about the size asked for, with thirty patterns", () => {
    expect(every().length).toBeGreaterThanOrEqual(300);
    expect(PATTERNS).toHaveLength(30);
  });

  it("has no name twice, and no player twice", () => {
    const names = every().map((n) => n.toLowerCase());
    expect(names.filter((n, i) => names.indexOf(n) !== i)).toEqual([]);
    const players = PLAYER_NAMES.map(([p]) => p);
    expect(players.filter((p, i) => players.indexOf(p) !== i)).toEqual([]);
  });

  it("has none of the words that never appear", () => {
    const bad = new RegExp(`\\b(${NEVER.join("|")})(s|es)?\\b`, "i");
    // "Injury Report" is the sheet every manager reads, not anyone's injury.
    const lines = [...every(), ...PATTERNS].map((n) => n.replace("Injury Report", ""));
    expect(lines.filter((n) => bad.test(n))).toEqual([]);
  });

  it("has a word in every pattern for the surname", () => {
    expect(PATTERNS.filter((p) => !p.includes("{name}"))).toEqual([]);
  });

  it("makes a clean name from any surname", () => {
    const starts = ["O'", "Mc", "St. ", "Van ", "Smith-", "De", "Le", "", "Mac", "A"];
    const ends = ["Brien", "Lamb", "Ng", "Jones", "Brown", "Lee"];
    const surnames = starts.flatMap((a) =>
      ends.flatMap((b) => Array.from({ length: 10 }, (_, i) => `${a}${b}${"son".slice(0, i % 4)}`)),
    );
    expect(surnames).toHaveLength(600);
    for (const surname of surnames) {
      for (const pattern of PATTERNS) {
        const name = withName(pattern, surname);
        expect(name.trim(), pattern).toBe(name);
        expect(name, pattern).not.toMatch(/ {2}|\{|\}/);
        expect(name, pattern).toContain(surname);
      }
    }
  });
});

describe("surnames", () => {
  it.each([
    ["Ja'Marr Chase", "Chase"],
    ["Kenneth Walker III", "Walker"],
    ["Marvin Harrison Jr.", "Harrison"],
    ["Amon-Ra St. Brown", "St. Brown"],
    ["Jaxon Smith-Njigba", "Smith-Njigba"],
    ["D'Andre Swift", "Swift"],
    ["Kyle Van Noy", "Van Noy"],
    ["Lamb", "Lamb"],
  ])("of %s is %s", (full, surname) => expect(surnameOf(full)).toBe(surname));

  it("gives two players of one name their patterns once", () => {
    const names = namesFor(["Aaron Jones", "Zay Jones"]);
    expect(new Set(names).size).toBe(names.length);
    expect(names.filter((n) => n === "Team Jones")).toHaveLength(1);
  });

  it("puts our own names first and doesn't open on one pattern", () => {
    const names = namesFor(["Ladd McConkey", "Some Body", "Other Person"]);
    expect(names[0]).toBe("Ladd of the Year");
    const openers = names.slice(3, 5);
    expect(new Set(openers.map((n) => n.replace(/Body|Person|McConkey/, ""))).size).toBe(2);
  });

  it("finds our player from part of a name, or uses the word typed", () => {
    expect(namesForTyped("mcconkey")[0]).toBe("Ladd of the Year");
    expect(namesForTyped("zzyzx")[0]).toBe("The Zzyzx Situation");
    expect(namesForTyped("  ")).toEqual([]);
  });
});

describe("length", () => {
  it("marks a name Sleeper or ESPN won't take", () => {
    expect(tooLong("Team Lamb")).toBeNull();
    expect(tooLong("a".repeat(SLEEPER_MAX))).not.toBe("Too long for Sleeper");
    expect(tooLong("a".repeat(SLEEPER_MAX + 1))).toBe("Too long for Sleeper and ESPN");
    expect(tooLong("a".repeat(ESPN_PART_MAX + 1))).toBe("Too long for ESPN");
    expect(tooLong("Fully Stocked Trophy Case")).toBeNull();
    expect(tooLong("Silence of the Whole League")).toContain("Sleeper");
  });

  it("marks every long name in the list", () => {
    for (const name of every()) {
      if (name.length > SLEEPER_MAX) expect(tooLong(name), name).not.toBeNull();
    }
  });
});

describe("ten at a time", () => {
  const many = Array.from({ length: 24 }, (_, i) => `n${i}`);
  it("goes round to the start", () => {
    expect(page(many, 0)).toHaveLength(SHOWN);
    expect(page(many, 20)).toEqual([
      "n20",
      "n21",
      "n22",
      "n23",
      "n0",
      "n1",
      "n2",
      "n3",
      "n4",
      "n5",
    ]);
    expect(page(["a"], 0)).toEqual(["a"]);
  });
});

describe("kept names", () => {
  it("are starred and unstarred on this device, and broken storage is empty", () => {
    const store = memoryStore();
    expect(toggleKept(store, "A")).toEqual(["A"]);
    expect(toggleKept(store, "B")).toEqual(["B", "A"]);
    expect(toggleKept(store, "A")).toEqual(["B"]);
    store.setItem(KEPT_KEY, "{");
    expect(loadKept(store)).toEqual([]);
  });
});

const LEAGUE = {
  week: 1,
  weeksCounted: 14,
  projectionsAt: null,
  teams: [
    {
      teamId: "1",
      label: "Mine",
      mine: true,
      record: "0-0",
      reserve: [],
      players: [
        { playerId: "1", name: "Ladd McConkey", position: "WR", team: "LAC", rosPoints: 1 },
        { playerId: "2", name: "Chargers", position: "DEF", team: "LAC", rosPoints: 1 },
      ],
    },
  ],
};

function withLeague() {
  const store = memoryStore();
  store.setItem("ontheclock.league.v1", '{"leagueId":"123456789","username":"sample"}');
  return store;
}

function mount(
  props: { status?: number; detail?: string; store?: ReturnType<typeof memoryStore> } = {},
) {
  const fetch = vi.fn(async (_url: string, _init?: RequestInit) =>
    Promise.resolve(
      Response.json(props.status === undefined ? LEAGUE : { detail: props.detail ?? "no" }, {
        status: props.status ?? 200,
      }),
    ),
  );
  const copy = vi.fn((_text: string) => Promise.resolve());
  const storage = props.store ?? withLeague();
  render(<TeamNamesPage serverUrl="https://s" storage={storage} fetch={fetch} copy={copy} />);
  return { fetch, copy, storage };
}

describe("the page", () => {
  it("starts on your own players when a league is chosen", async () => {
    const { fetch } = mount();
    expect(await screen.findByText("Ladd of the Year")).toBeTruthy();
    expect(fetch.mock.calls[0]?.[0]).toContain(
      "/api/v1/sleeper/leagues/123456789/trade-league?user=sample",
    );
    expect(screen.queryByText("Team Chargers")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Show me others" }));
    await waitFor(() => expect(screen.queryByText("Ladd of the Year")).toBeNull());
  });

  it("copies on a tap and keeps a starred name", async () => {
    const { copy, storage } = mount();
    fireEvent.click(await screen.findByText("Ladd of the Year"));
    expect(copy).toHaveBeenCalledWith("Ladd of the Year");
    expect(await screen.findByText(`${COPIED}: Ladd of the Year`)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Keep Ladd of the Year" }));
    expect(loadKept(storage)).toEqual(["Ladd of the Year"]);
    expect(await screen.findByText("Kept on this device")).toBeTruthy();
  });

  it("says so when copying is refused", async () => {
    render(<TeamNamesPage copy={() => Promise.reject(new Error("no"))} />);
    fireEvent.click(screen.getByText("Ring Shopping"));
    expect(await screen.findByText(NOT_COPIED)).toBeTruthy();
  });

  it.each([
    ["not drafted", { status: 409, detail: "this league hasn't drafted yet" }],
    ["not begun", { status: 409, detail: "trades are analyzed in the regular season" }],
  ])("starts on any player when the league is %s", async (_when, answer) => {
    mount(answer);
    expect(await screen.findByLabelText("A player's name")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Your players" }));
    expect(await screen.findByText(PLAYERS_LATER)).toBeTruthy();
    // Tapped now: the page leaves the person there.
    expect(screen.queryByLabelText("A player's name")).toBeNull();
  });

  it("asks to sign in when the server wants a key", async () => {
    mount({ status: 401 });
    expect(await screen.findByRole("link", { name: "Sign in on the League page" })).toBeTruthy();
  });

  it("sends someone with no league to the League page", async () => {
    const { fetch } = mount({ store: memoryStore() });
    fireEvent.click(screen.getByRole("button", { name: "Your players" }));
    expect(
      await screen.findByRole("link", { name: "Choose your league on the League page" }),
    ).toBeTruthy();
    expect(fetch).not.toHaveBeenCalled();
  });

  it("makes names from a typed player and shows a theme", () => {
    mount({ store: memoryStore() });
    fireEvent.click(screen.getByRole("button", { name: "Any player" }));
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "bowers" } });
    expect(screen.getByText("Bowers of Power")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Themes" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Theme" }), {
      target: { value: "Food" },
    });
    expect(screen.getByText("Nacho Average Team")).toBeTruthy();
  });
});
