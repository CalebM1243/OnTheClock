/** The lineup on the No signal screen (#2981): offline.js run on offline.html's own body. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { seenMark } from "../src/league/choice";
import { keepAnswer, LAST_ANSWER_KEY } from "../src/league/last-answer";
import { sameGameWeek } from "../src/league/stale-lineup";
import { forgetOnDevice } from "../src/site/sign-out";
import { markFor, watchSignInLinks } from "../src/site/account-probe";
import { noteSignedIn, stay } from "../src/site/signed-in-note";
import { shortSlot } from "../src/league/slot-name";

const PUBLIC = join(import.meta.dirname, "../src/dashboard/public");
const read = (file: string): string => readFileSync(join(PUBLIC, file), "utf8");
const BODY = /<body>([\s\S]*)<\/body>/.exec(read("offline.html"))?.[1] ?? "";

// A Sunday, 1 PM in Chicago.
const NOW = Date.parse("2026-12-27T19:00:00Z");
const HOUR = 3_600_000;
const DAY = 24 * HOUR;
const TOKEN = "k".repeat(24);

const player = (name: string, more: object = {}) => ({
  playerId: name,
  name,
  position: "RB",
  team: "DET",
  injury: null,
  projected: 17.3,
  ...more,
});

const lineup = (more: object = {}) => ({
  week: 16,
  team: "My team",
  startersKnown: true,
  pointsSet: 101.2,
  oddsSet: 0.61,
  best: [{ slot: "QB", player: player("Best Quarterback") }],
  changes: [{ start: player("Bench Swap"), sit: null }],
  ...more,
});

interface Kept {
  league?: string;
  platform?: string;
  username?: string | null;
  who?: string;
  at?: number;
  name?: string;
  body?: unknown;
}

function keep(over: Kept = {}): void {
  const id = {
    what: "lineup",
    platform: over.platform ?? "sleeper",
    league: over.league ?? "111",
    username: over.username === undefined ? "me" : over.username,
    who: over.who ?? seenMark(TOKEN),
  };
  keepAnswer(localStorage, id, over.body ?? lineup(), over.at ?? NOW - HOUR, over.name ?? "Office");
}

/** Opens the screen: the names of its cards, and its words. */
function open(storage: Pick<Storage, "getItem"> = localStorage): {
  cards: HTMLElement[];
  text: string;
} {
  const parsed = new DOMParser().parseFromString(`<body>${BODY}</body>`, "text/html");
  document.body.replaceChildren(...parsed.body.childNodes);
  const ready: (() => void)[] = [];
  const doc = new Proxy(document, {
    get(target, key) {
      if (key === "addEventListener")
        return (type: string, f: () => void) => {
          if (type === "DOMContentLoaded") ready.push(f);
        };
      const value = Reflect.get(target, key) as unknown;
      return typeof value === "function" ? value.bind(target) : value;
    },
  });
  // eslint-disable-next-line @typescript-eslint/no-implied-eval
  new Function(
    "window",
    "document",
    "location",
    "localStorage",
    "sessionStorage",
    "fetch",
    "setInterval",
    read("offline.js"),
  )(
    { addEventListener: () => undefined },
    doc,
    location,
    storage,
    sessionStorage,
    vi.fn(),
    vi.fn(),
  );
  for (const f of ready) f();
  const cards = [...document.querySelectorAll("section")];
  return { cards, text: document.querySelector("[data-lineups]")?.textContent ?? "" };
}

beforeEach(() => {
  vi.useFakeTimers({ now: NOW });
  localStorage.clear();
  stay();
  localStorage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: TOKEN }));
  localStorage.setItem("ontheclock.league.v1", JSON.stringify({ leagueId: "111", username: "me" }));
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
});

describe("a kept lineup on the No signal screen", () => {
  it("lists the league, week, time and starters, and no advice", () => {
    keep({
      body: lineup({
        best: [
          { slot: "SUPER_FLEX", player: player("Ann Arm", { injury: "Questionable" }) },
          { slot: "FLEX", player: null },
        ],
      }),
    });
    const { cards, text } = open();
    expect(cards).toHaveLength(1);
    expect(text).toContain("Office");
    expect(text).toContain("Week 16 · As it was at ");
    expect(text).toContain("SFLX");
    expect(text).toContain("Ann Arm");
    expect(text).toContain("RB · DET");
    expect(text).toMatch(/Questionable, as of \d+:\d\d/);
    expect(text).toContain("Empty");
    expect(text).not.toMatch(/17\.3|101\.2|61%|Bench Swap/);
    expect(shortSlot("SUPER_FLEX")).toBe("SFLX");
  });

  it("names the day when it isn't today", () => {
    keep({ at: NOW - 2 * DAY });
    expect(open().text).toMatch(/As it was (Thursday|Friday|Saturday) at /);
  });

  it("shows the lineup as set, not the suggested one, and a bench the answer holds", () => {
    keep({
      body: lineup({
        setSeats: [{ slot: "QB", player: player("Set Quarterback") }],
        bench: [player("Sat Down"), { playerId: "x" }],
      }),
    });
    const { text } = open();
    expect(text).toContain("Set Quarterback");
    expect(text).not.toContain("Best Quarterback");
    expect(text).toContain("BenchSat Down");
  });

  it("writes names as text, never as HTML", () => {
    keep({
      name: "<b>League</b>",
      body: lineup({ best: [{ slot: "QB", player: player("<b>") }] }),
    });
    const { text } = open();
    expect(text).toContain("<b>League</b>");
    expect(document.querySelector("[data-lineups] li b b, h2 b")).toBeNull();
  });

  it("shows at most three leagues, the newest first", () => {
    for (let i = 1; i <= 3; i += 1) keep({ league: `${i}`, name: `L${i}`, at: NOW - i * HOUR });
    keep({ league: "9", platform: "espn", username: null, name: "Newest", at: NOW - 1000 });
    const names = open().cards.map((c) => c.querySelector("h2")?.textContent);
    expect(names).toEqual(["Newest", "L1", "L2"]);
  });

  it("takes a name it wasn't kept with from the saved choice, else the team", () => {
    keep({ name: "" });
    keep({ league: "222", name: "" });
    localStorage.setItem(
      "ontheclock.league.v1",
      JSON.stringify({ leagueId: "111", username: "me", name: "Chosen one" }),
    );
    const names = open().cards.map((c) => c.querySelector("h2")?.textContent);
    expect(names.sort()).toEqual(["Chosen one", "My team"]);
  });

  it("shows nothing from last week, or older than seven days", () => {
    // Monday 8 PM to Tuesday 5 AM in New York: the week has ended.
    const tuesday = Date.parse("2026-12-29T10:00:00Z");
    keep({ at: Date.parse("2026-12-29T01:00:00Z") });
    vi.setSystemTime(tuesday);
    expect(sameGameWeek(Date.parse("2026-12-29T01:00:00Z"), tuesday)).toBe(false);
    expect(open().cards).toHaveLength(0);
    localStorage.removeItem(LAST_ANSWER_KEY);
    vi.setSystemTime(NOW);
    keep({ at: NOW - 8 * DAY });
    expect(open().cards).toHaveLength(0);
  });

  it("draws nothing for a damaged answer, and still draws the good ones", () => {
    const bad: unknown[] = [
      null,
      "x",
      { week: "16" },
      lineup({ startersKnown: false }),
      lineup({ bestBall: true }),
      lineup({ knockedOut: { week: 3 } }),
      lineup({ best: "no" }),
      lineup({ best: [{ slot: "QB", player: { name: 7 } }] }),
    ];
    for (const body of bad) {
      localStorage.removeItem(LAST_ANSWER_KEY);
      keep({ body: body ?? {} });
      expect(open().cards, JSON.stringify(body)).toHaveLength(0);
    }
    keep({ league: "5" });
    expect(open().cards).toHaveLength(1);
    localStorage.setItem(LAST_ANSWER_KEY, "{not json");
    expect(open().cards).toHaveLength(0);
  });

  it("draws nothing when storage throws", () => {
    keep();
    const blocked = {
      getItem: (): string | null => {
        throw new Error("blocked");
      },
    };
    expect(open(blocked).cards).toHaveLength(0);
    expect(document.body.textContent).toContain("No signal");
  });

  it("never shows another key's, another account's or another Sleeper name's", () => {
    keep({ who: seenMark("another key") });
    keep({ league: "2", username: "a-friend" });
    expect(open().cards).toHaveLength(0);
  });

  it("goes by the account signed in here where there is no access key", () => {
    localStorage.removeItem("ontheclock.dashboard.v1");
    keep({ who: "abc" });
    expect(open().cards).toHaveLength(0);
    noteSignedIn(localStorage, true, "abc");
    expect(open().cards).toHaveLength(1);
    noteSignedIn(localStorage, true, "someone-else");
    expect(open().cards).toHaveLength(0);
    noteSignedIn(localStorage, true, "abc");
    noteSignedIn(localStorage, false); // the sign-in ran out
    expect(localStorage.getItem("ontheclock.account.mark.v1")).toBeNull();
    expect(open().cards).toHaveLength(0);
  });

  it("drops the mark when a sign-in can't say who, and when someone sets off to sign in", () => {
    localStorage.removeItem("ontheclock.dashboard.v1");
    keep({ who: "abc" });
    noteSignedIn(localStorage, true, "abc");
    noteSignedIn(localStorage, true);
    expect(open().cards).toHaveLength(0);
    noteSignedIn(localStorage, true, "abc");
    watchSignInLinks(document);
    const link = document.body.appendChild(document.createElement("a"));
    link.href = "/auth/google/start?next=%2Fapp%2F";
    link.addEventListener("click", (event) => event.preventDefault());
    link.click();
    expect(localStorage.getItem("ontheclock.account.mark.v1")).toBeNull();
    // The page asked who is here before the tap; the answer comes after it.
    noteSignedIn(localStorage, true, "abc");
    expect(localStorage.getItem("ontheclock.account.mark.v1")).toBeNull();
    expect(open().cards).toHaveLength(0);
    expect(markFor(undefined)).toBeNull();
    expect(markFor("a@b.c")).toBe(seenMark("google:a@b.c"));
  });

  it("shows nothing after signing out", () => {
    noteSignedIn(localStorage, true, seenMark(TOKEN));
    keep();
    expect(open().cards).toHaveLength(1);
    forgetOnDevice(localStorage);
    expect(localStorage.getItem("ontheclock.account.mark.v1")).toBeNull();
    expect(open().cards).toHaveLength(0);
  });

  it("leaves the screen as it was with nothing kept", () => {
    const { cards, text } = open();
    expect(cards).toHaveLength(0);
    expect(text).toBe("");
  });
});
