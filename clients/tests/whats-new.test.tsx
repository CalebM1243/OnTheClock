import { cleanup, render, screen } from "@testing-library/preact";
import { existsSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it } from "vitest";

import { NewApp } from "../src/new/NewApp";
import { NEW_CSS } from "../src/new/styles";
import { weeksOf } from "../src/new/weeks";
import { parseDeepLink } from "../src/league/deep-link";
import { PLACES } from "../src/site/jump-list";
import { ADDED_PAGES, newPages } from "../src/site/new-pages";
import { TWO_FROM } from "../src/site/wide";
import { noteSignedIn, SIGNED_IN_NOTE } from "../src/site/signed-in-note";
import { saveRemembered } from "../src/dashboard/remembered";
import { BIG_NEWS, DOT_DAYS, hasNews, markNewsSeen, SEEN_KEY } from "../src/site/whats-new";
import {
  daysAgo,
  FILE_NAME,
  GROUPS,
  groupOf,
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

  it("has its added pages named for search, which loads them without the words", () => {
    const added = WHATS_NEW.flatMap((item) =>
      item.page === undefined ? [] : [`${item.date} ${item.page}`],
    );
    expect(ADDED_PAGES.map((one) => `${one.date} ${one.page}`).sort()).toEqual(added.sort());
    const places = PLACES.map((place) => place.href);
    for (const one of ADDED_PAGES) expect(places).toContain(one.page);
  });

  it("links only to pages that exist", () => {
    for (const item of WHATS_NEW) {
      const folder = item.href.split("#")[0]?.replace(/^\/app\//, "") ?? "?";
      expect(existsSync(resolve(__dirname, "../src/dashboard", folder, "index.html"))).toBe(true);
    }
  });
});

describe("the addresses on the League page", () => {
  const tabs = WHATS_NEW.filter((item) => item.href.startsWith("/app/league/#"));
  it.each(tabs.map((item) => [item.title, item.href.replace("/app/league/", "")]))(
    "%s opens its own page (%s)",
    (_title, hash) => {
      expect(parseDeepLink(hash), "an address the League page doesn't know").not.toBeNull();
    },
  );
});

describe("the files behind the list", () => {
  const file = (title: string) => ({ title, text: "It changed.", href: "/app/" });

  it("are named by day, time and words, and hold nothing but an entry", () => {
    expect(Object.keys(WHATS_NEW_FILES)).toHaveLength(WHATS_NEW.length);
    for (const [path, held] of Object.entries(WHATS_NEW_FILES)) {
      expect(path).toMatch(FILE_NAME);
      expect(["adds", "big", "group", "href", "page", "text", "title"]).toEqual(
        expect.arrayContaining(Object.keys(held).sort()),
      );
      if (held.group !== undefined) expect(GROUPS).toContain(held.group);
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

  it("marks everything seen, folded weeks too", async () => {
    const store = memory();
    render(<NewApp storage={store} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("What's new");
    expect(screen.getByRole("heading", { name: "This week" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^Phone alerts before kickoff/ })).toBeTruthy();
    await new Promise((done) => setTimeout(done, 50));
    expect(store.getItem(SEEN_KEY)).toBe(WHATS_NEW[0]?.date);
  });
});

const NOW = new Date("2027-03-12T18:00:00Z");
const change = (title: string, date: string, more: Partial<WhatsNew> = {}): WhatsNew => ({
  ...entry(date),
  title,
  ...more,
});

describe("this week", () => {
  const page = (entries: readonly WhatsNew[]) =>
    render(<NewApp storage={memory()} entries={entries} now={NOW} />);
  const opens = () => screen.queryAllByRole("link", { name: /^Open: / });

  it("has no cards without a big change, only lines by group", () => {
    page([change("A small one", "2027-03-11", { href: "/app/league/" })]);
    expect(opens()).toHaveLength(0);
    expect(screen.getByRole("heading", { name: "Your league" })).toBeTruthy();
    expect(screen.getByRole("link", { name: /A small one/ })).toBeTruthy();
    expect(screen.queryByText("It changed.")).toBeNull();
  });

  it("gives one big change its sentence and a button", () => {
    page([change("The big one", "2027-03-11", { big: true })]);
    expect(opens().map((link) => link.getAttribute("aria-label"))).toEqual(["Open: The big one"]);
    screen.getByText("It changed.");
  });

  it("shows three of five big ones as cards and the other two as lines", () => {
    page(["A", "B", "C", "D", "E"].map((name) => change(name, "2027-03-11", { big: true })));
    expect(opens()).toHaveLength(3);
    expect(screen.getByRole("link", { name: /^D$/ })).toBeTruthy();
    expect(screen.getByRole("link", { name: /^E$/ })).toBeTruthy();
  });

  it("lists new pages, and folds the smaller changes under their number", () => {
    page([
      change("A new page", "2027-03-11", { href: "/app/today/", adds: true }),
      change("A small one", "2027-03-11", { href: "/app/board/" }),
      change("Another", "2027-03-11", { href: "/app/board/" }),
    ]);
    expect(screen.getByRole("link", { name: /A new page/ }).closest("details")).toBeNull();
    const fold = screen.getByText("2 smaller changes").closest("details");
    expect(fold?.open).toBe(false);
    expect(fold?.querySelectorAll("a")).toHaveLength(2);
  });

  it("says so in a week with nothing, and folds what came before", () => {
    page([change("Old", "2027-03-01", { big: true })]);
    screen.getByText("Nothing new in the last seven days.");
    expect(opens()).toHaveLength(0);
    const earlier = document.querySelector("details");
    expect(earlier?.open).toBe(false);
    expect(earlier?.querySelector("summary")?.textContent).toMatch(/^\w{3} \d+ to \w{3} \d+$/);
  });

  it("counts days on the reader's own calendar", () => {
    const at = new Date(2027, 2, 12, 0, 30);
    const late = { ...entry("2027-03-11"), at: new Date(2027, 2, 11, 23, 30).toISOString() };
    expect(daysAgo(late, at)).toBe(1);
    expect(weeksOf([late], at).earlier).toEqual([]);
  });

  it("takes the group from the file, else from the address", () => {
    const from = (href: string) => groupOf(change("A", "2027-03-11", { href }));
    expect(from("/app/account/#alerts")).toBe("Alerts");
    expect(from("/app/league/#nfl-games")).toBe("NFL");
    expect(from("/app/guillotine/")).toBe("Your league");
    expect(from("/app/board/")).toBe("Draft");
    expect(from("/app/")).toBe("Draft");
    expect(from("/app/host/")).toBe("Draft");
    expect(from("/app/rankings/")).toBe("Players");
    expect(from("/app/teams/#free")).toBe("NFL");
    expect(from("/app/account/")).toBe("Small things");
    expect(groupOf(change("A", "2027-03-11", { group: "NFL" }))).toBe("NFL");
  });
});

describe("new in site search", () => {
  it("is for two weeks", () => {
    const pages = (date: string) => newPages(NOW, [{ date, page: "/app/board/" }]);
    expect([...pages("2027-02-27")]).toEqual(["/app/board/"]);
    expect(pages("2027-02-26").size).toBe(0);
  });
});

describe("the page on a computer", () => {
  it("lays each group out as two columns, and keeps the one-column cap below that", () => {
    render(<NewApp storage={memory()} />);
    for (const list of document.querySelectorAll(".otn-list:not(.otn-bests)"))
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

describe("someone brand new with an access key", () => {
  it("is not greeted by a dot for changes made before they came", () => {
    const store = memory();
    saveRemembered(store, { token: "otc_new", draftId: null, slots: {} });
    expect(store.getItem(SEEN_KEY)).toBe(today);
    expect(hasNews(store, new Date(), BIG_NEWS)).toBe(false);
  });

  it("leaves the dot of someone already here alone", () => {
    const store = memory({ "ontheclock.league.v1": "{}" });
    saveRemembered(store, { token: "otc_new", draftId: null, slots: {} });
    expect(store.getItem(SEEN_KEY)).toBeNull();
    const plain = memory();
    saveRemembered(plain, { token: "", draftId: null, slots: {} });
    expect(plain.getItem(SEEN_KEY)).toBeNull();
  });
});
