import { cleanup, render, screen } from "@testing-library/preact";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import { monthName, NewApp } from "../src/new/NewApp";
import { NEW_CSS } from "../src/new/styles";
import { TWO_FROM } from "../src/site/wide";
import { noteSignedIn, SIGNED_IN_NOTE } from "../src/site/signed-in-note";
import { BIG_NEWS, DOT_DAYS, hasNews, markNewsSeen, SEEN_KEY } from "../src/site/whats-new";
import {
  FILE_NAME,
  newestFirst,
  WHATS_NEW,
  WHATS_NEW_FILES,
  type WhatsNew,
} from "../src/site/whats-new-list";

afterEach(cleanup);

function memory(initial: Record<string, string> = {}) {
  const held = new Map(Object.entries(initial));
  return {
    getItem: (key: string) => held.get(key) ?? null,
    setItem: (key: string, value: string) => void held.set(key, value),
  };
}

const entry = (date: string, big = false): WhatsNew => ({
  date,
  title: "One change",
  text: "It changed.",
  href: "/app/",
  big,
});
const BIG = [entry("2027-03-10", true)];
const today = new Date().toISOString().slice(0, 10);
const day = (date: string) => new Date(`${date}T12:00:00Z`);

describe("the list", () => {
  it("is newest first, short, and never in the future", () => {
    const dates = WHATS_NEW.map((item) => item.date);
    expect(dates).toEqual([...dates].sort().reverse());
    for (const item of WHATS_NEW) {
      expect(item.title.split(" ").length).toBeLessThanOrEqual(6);
      expect(item.text.match(/[.!?](\s|$)/g)).toHaveLength(1);
      expect(item.text).not.toMatch(/!|\bwin(s)? more\b|\bv?\d+\.\d+\b/i);
      expect(Date.parse(item.date)).toBeLessThanOrEqual(Date.now());
    }
  });

  it("has its big changes named for the dot, which every page loads without the words", () => {
    const big = WHATS_NEW.filter((item) => item.big === true).map((item) => item.date);
    expect(BIG_NEWS.map((item) => item.date)).toEqual([...new Set(big)]);
  });

  it("holds at most five a month after the opening list", () => {
    const months = WHATS_NEW.map((item) => item.date.slice(0, 7)).filter((m) => m > "2026-12");
    for (const month of months) {
      expect(months.filter((m) => m === month).length).toBeLessThanOrEqual(5);
    }
  });

  it("links only to pages that exist", () => {
    for (const item of WHATS_NEW) {
      const folder = item.href.split("#")[0]?.replace(/^\/app\//, "") ?? "?";
      expect(existsSync(resolve(__dirname, "../src/dashboard", folder, "index.html"))).toBe(true);
    }
  });
});

describe("the files behind the list", () => {
  const file = (title: string) => ({ title, text: "It changed.", href: "/app/" });

  it("are named by day, time and words, and hold nothing but an entry", () => {
    expect(Object.keys(WHATS_NEW_FILES)).toHaveLength(WHATS_NEW.length);
    for (const [path, held] of Object.entries(WHATS_NEW_FILES)) {
      expect(path).toMatch(FILE_NAME);
      expect(["big", "href", "text", "title"]).toEqual(
        expect.arrayContaining(Object.keys(held).sort()),
      );
      expect(held).toMatchObject({ title: expect.any(String), text: expect.any(String) });
      expect(held.href).toMatch(/^\/app\//);
    }
  });

  it("are listed newest first, by day and then by time", () => {
    const list = newestFirst({
      "./whats-new/2027-01-02-0900-b.json": file("B"),
      "./whats-new/2027-01-01-2300-a.json": file("A"),
      "./whats-new/2027-01-02-1500-c.json": file("C"),
    });
    expect(list.map((one) => [one.date, one.title])).toEqual([
      ["2027-01-02", "C"],
      ["2027-01-02", "B"],
      ["2027-01-01", "A"],
    ]);
  });

  it("refuse a name without its day", () => {
    expect(() => newestFirst({ "./whats-new/games-left.json": file("A") })).toThrow(/file name/);
  });
});

describe("the dot", () => {
  it("is not shown on a first visit, which leaves nothing behind", () => {
    const store = memory();
    expect(hasNews(store, day("2027-03-11"), BIG)).toBe(false);
    expect(store.getItem(SEEN_KEY)).toBeNull();
  });

  it("is shown to someone coming back", () => {
    expect(hasNews(memory({ [SEEN_KEY]: "2026-12-24" }), day("2027-03-11"), BIG)).toBe(true);
    const used = memory({ "ontheclock.league.v1": "{}" });
    expect(hasNews(used, day("2027-03-11"), BIG)).toBe(true);
  });

  it("goes once the page was opened", () => {
    const store = memory({ [SEEN_KEY]: "2026-12-24" });
    markNewsSeen(store, BIG);
    expect(hasNews(store, day("2027-03-11"), BIG)).toBe(false);
  });

  it("goes after two weeks", () => {
    const store = memory({ [SEEN_KEY]: "2026-12-24" });
    expect(DOT_DAYS).toBe(14);
    expect(hasNews(store, day("2027-03-23"), BIG)).toBe(true);
    expect(hasNews(store, day("2027-03-24"), BIG)).toBe(false);
  });

  it("is not shown when saved data is blocked", () => {
    const blocked = {
      getItem: (): string | null => {
        throw new Error("blocked");
      },
      setItem: () => {
        throw new Error("blocked");
      },
    };
    expect(hasNews(blocked, day("2027-03-11"), BIG)).toBe(false);
    expect(() => markNewsSeen(blocked, BIG)).not.toThrow();
  });

  it("is not set off by a small change", () => {
    const store = memory({ [SEEN_KEY]: "2026-12-24" });
    expect(hasNews(store, day("2027-03-11"), [entry("2027-03-10")])).toBe(false);
  });
});

describe("the page", () => {
  it("dots what a returning person has not seen", () => {
    render(<NewApp storage={memory({ [SEEN_KEY]: "2026-12-01" })} entries={[entry(today)]} />);
    expect(screen.getByRole("img", { name: "Something new" })).toBeTruthy();
  });

  it("lists the changes by month and marks them seen", async () => {
    const store = memory();
    render(<NewApp storage={store} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("What's new");
    expect(screen.getByRole("heading", { name: monthName("2026-12-01") })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^Phone alerts before kickoff/ })).toBeTruthy();
    await new Promise((done) => setTimeout(done, 50));
    expect(store.getItem(SEEN_KEY)).toBe(WHATS_NEW[0]?.date);
  });
});

describe("the page on a computer", () => {
  it("lays each month out as two columns, and keeps the one-column cap below that", () => {
    render(<NewApp storage={memory()} />);
    for (const list of document.querySelectorAll(".otn-list"))
      expect(list.classList.contains("ots-list2")).toBe(true);
    expect(NEW_CSS).toContain(`@media not all and ${TWO_FROM}`);
  });
});

describe("a visitor who has never signed in", () => {
  const entries = [entry("2027-07-10"), { ...entry("2026-12-24"), title: "An older change" }];
  const shown = (store: ReturnType<typeof memory>, opened: string | null) =>
    render(<NewApp storage={store} entries={entries} opened={opened} />);

  it("sees everything while the day sign-up opened isn't known", () => {
    shown(memory(), null);
    screen.getByText("An older change");
  });

  it("isn't told of changes from before they could sign up", () => {
    shown(memory(), "2027-07-01");
    screen.getByText("One change");
    expect(screen.queryByText("An older change")).toBeNull();
  });

  it("hears there is nothing new when nothing is left", () => {
    shown(memory(), "2027-08-01");
    screen.getByText("Nothing new yet. The guide shows what's here.");
  });

  it("sees everything once signed in", () => {
    shown(memory({ [SIGNED_IN_NOTE]: "1" }), "2027-08-01");
    screen.getByText("An older change");
  });
});

describe("someone brand new", () => {
  const later = (days: number) => new Date(Date.now() + days * 86_400_000);
  const dateIn = (days: number) => later(days).toISOString().slice(0, 10);

  it("has no dot after the first sign-in, nor on the next visit", () => {
    const store = memory();
    noteSignedIn(store, true);
    expect(store.getItem(SEEN_KEY)).toBe(today);
    expect(hasNews(store, later(0), [entry(dateIn(-1), true)])).toBe(false);
    noteSignedIn(store, true);
    expect(hasNews(store, later(1), [entry(dateIn(-1), true)])).toBe(false);
  });

  it("has a dot for a change made after that", () => {
    const store = memory();
    noteSignedIn(store, true);
    expect(hasNews(store, later(2), [entry(dateIn(1), true)])).toBe(true);
  });

  it("leaves someone coming back their dot", () => {
    for (const key of ["ontheclock.dashboard.v1", "ontheclock.league.v1"]) {
      const store = memory({ [key]: "{}" });
      noteSignedIn(store, true);
      expect(store.getItem(SEEN_KEY)).toBeNull();
    }
    const read = memory({ [SEEN_KEY]: "2026-01-01" });
    noteSignedIn(read, true);
    expect(read.getItem(SEEN_KEY)).toBe("2026-01-01");
  });

  it("is signed in all the same where storage is blocked", () => {
    const blocked = {
      getItem: (): string | null => {
        throw new Error("blocked");
      },
      setItem: (): void => {
        throw new Error("blocked");
      },
    };
    expect(() => noteSignedIn(blocked, true)).not.toThrow();
  });
});
