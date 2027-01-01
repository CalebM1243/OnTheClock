/**
 * The colour script that goes inline in every page's head (src/site/theme-init.js) and
 * the content security policy that allows it by its hash (backend api/web.py). One shared
 * file, compared from both sides (the backend's test_web.py does the same).
 */
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { describe, expect, it, vi } from "vitest";

import { ROW_KEY } from "../src/league/after-tabs";
import { rememberCount } from "../src/league/league-count";
import { newsDay } from "../src/league/news-day";
import { browserTabHistory } from "../src/league/tab-history";
import { isStranger } from "../src/dashboard/front/stranger";
import { FRONT_PEEK_KEY, SAVED_LEAGUE_KEYS } from "../src/site/saved-league";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";
import { themeInitHash, themeInitScript, withThemeInit } from "../scripts/theme-init-plugin.mjs";

const root = join(__dirname, "..", "..");
const script = readFileSync(join(__dirname, "..", "src/site/theme-init.js"), "utf8").trim();

/** The files the last run asked for ahead of the page. */
let asked: string[] = [];

/** The attributes the script puts on the page, with this in storage and in the address. */
function attributes(
  saved: Readonly<Record<string, string>>,
  search = "",
  throws = false,
  hash = "",
  state: unknown = null,
  pathname = "/app/league/",
): ReadonlyMap<string, string> {
  const attrs = new Map<string, string>();
  asked = [];
  const names = Object.keys(saved);
  const storage = {
    length: names.length,
    key: (i: number) => names[i] ?? null,
    getItem: (name: string): string | null => {
      if (throws) throw new Error("blocked");
      return saved[name] ?? null;
    },
  };
  const page = {
    documentElement: { setAttribute: (k: string, v: string) => attrs.set(k, v) },
    currentScript: { getAttribute: () => "assets/a.js assets/b.js" },
    createElement: () => ({ rel: "", href: "" }),
    head: { appendChild: (link: { href: string }) => asked.push(link.href) },
  };
  // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the repo's own file
  new Function("localStorage", "document", "location", "history", script)(
    storage,
    page,
    { search, hash, pathname },
    { state },
  );
  return attrs;
}

function run(stored: string | null, throws = false): string | null {
  const saved = stored === null ? {} : { "ontheclock.theme.v1": stored };
  return attributes(saved, "", throws).get("data-theme") ?? null;
}

describe("theme-init.js", () => {
  it("is what the CSP allows, by its SHA-256 hash", () => {
    const web = readFileSync(join(root, "backend/src/ontheclock/api/web.py"), "utf8");
    const hash = /THEME_INIT_HASH = "(sha256-[^"]+)"/.exec(web)?.[1];
    const mine = `sha256-${createHash("sha256").update(script).digest("base64")}`;
    expect(hash).toBe(mine);
    expect(themeInitHash()).toBe(mine);
    expect(themeInitScript()).toBe(script);
  });

  it("keeps a place for last week's result on the days it is told (news-day.ts)", () => {
    // Midday of each day of a week, winter and summer: the hours by midnight don't matter.
    for (const first of ["2026-12-27T17:00:00Z", "2026-09-20T17:00:00Z"])
      for (let day = 0; day < 7; day += 1) {
        const now = Date.parse(first) + day * 86_400_000;
        vi.useFakeTimers({ now });
        expect(attributes({}).has("data-news")).toBe(newsDay(now));
        vi.useRealTimers();
      }
    // Out of season there is no week to tell of.
    vi.useFakeTimers({ now: Date.parse("2027-07-20T12:00:00Z") });
    expect(attributes({}).has("data-news")).toBe(false);
    vi.useRealTimers();
  });

  it("does not take a visitor for a known one because of the pages they opened", () => {
    const held = { "ontheclock.lately.pages.v1": '["/app/"]' };
    expect(attributes(held).has("data-known")).toBe(false);
  });

  it("does not take a visitor who only looked at their league for a known one", () => {
    expect(attributes({ [FRONT_PEEK_KEY]: "me_myself" }).has("data-known")).toBe(false);
    expect(asked).toEqual([]);
    const both = { [FRONT_PEEK_KEY]: "me_myself", [SIGNED_IN_NOTE]: "1" };
    expect(attributes(both).has("data-known")).toBe(true);
  });

  it("names the League tab about to open as the page will: the link's, else the history's", () => {
    const tab = (hash: string, state: unknown = null) =>
      attributes({}, "", false, hash, state).get("data-tab");
    const kept = { state: null as unknown };
    browserTabHistory({
      history: {
        state: null,
        pushState: () => undefined,
        replaceState: (state) => void (kept.state = state),
      },
      addEventListener: () => undefined,
      removeEventListener: () => undefined,
    }).replace("trade");
    expect(tab("")).toBe("week");
    expect(tab("", kept.state)).toBe("trade");
    expect(tab("#lineup/espn/123", kept.state)).toBe("lineup");
    expect(tab("#waivers")).toBe("waivers");
    expect(tab("#lineups")).toBe("week");
  });

  it("names the tabs of a finished league as they were last kept, and none otherwise", () => {
    const row = (kept?: string) =>
      attributes(kept === undefined ? {} : { [ROW_KEY]: kept }).get("data-row");
    expect(row("recap standings league-history")).toBe("recap standings league-history");
    expect(row("")).toBeUndefined();
    expect(row()).toBeUndefined();
  });

  it("opens on all leagues for someone in several, as the page does, unless a tab is asked for", () => {
    const opens = (n: number | null, hash = "", state: unknown = null) => {
      const store = new Map<string, string>();
      const list = Array.from({ length: n ?? 0 }, (_, i) => ({
        name: `L${i}`,
        over: false,
        platform: "sleeper" as const,
      }));
      if (n !== null)
        rememberCount(
          {
            getItem: (key) => store.get(key) ?? null,
            setItem: (key, value) => void store.set(key, value),
          },
          { leagues: list, failed: [], needsKey: null },
          1_798_000_000_000,
        );
      const attrs = attributes(Object.fromEntries(store), "", false, hash, state);
      return [attrs.get("data-tab"), attrs.has("data-several")];
    };
    expect(opens(null)).toEqual(["week", false]);
    expect(opens(0)).toEqual(["week", false]);
    expect(opens(1)).toEqual(["week", false]);
    expect(opens(2)).toEqual(["leagues", true]);
    expect(opens(12)).toEqual(["leagues", true]);
    expect(opens(2, "#lineup")).toEqual(["lineup", true]);
    expect(opens(2, "", { "ontheclock-league-tab": "trade" })).toEqual(["trade", true]);
  });

  it("sets data-theme only for the two known words", () => {
    expect(run("light")).toBe("light");
    expect(run("dark")).toBe("dark");
    expect(run("purple")).toBeNull();
    expect(run("")).toBeNull();
    expect(run(null)).toBeNull();
  });

  it("marks a browser that has used the app, not one that only chose its colors", () => {
    const known = (kept: Record<string, string>): boolean => attributes(kept).has("data-known");
    expect(known({ "ontheclock.theme.v1": "dark", "ontheclock.league.v1": "{}" })).toBe(true);
    expect(known({ "ontheclock.dashboard.v1": "{}" })).toBe(true);
    expect(known({ "ontheclock.theme.v1": "dark" })).toBe(false);
    expect(known({ "ontheclock.league.v1": "", other: "x" })).toBe(false);
    expect(known({})).toBe(false);
  });

  it("does nothing, and does not throw, when storage is blocked", () => {
    expect(run("dark", true)).toBeNull();
  });

  it("notes someone who has been here, so the front page isn't drawn for them", () => {
    const known = (saved: Record<string, string>, search = ""): boolean =>
      attributes(saved, search).has("data-known");
    expect(known({ "ontheclock.dashboard.v1": "{}" })).toBe(true);
    expect(known({ [SIGNED_IN_NOTE]: "1" })).toBe(true);
    for (const key of SAVED_LEAGUE_KEYS) expect(known({ [key]: "x" }), key).toBe(true);
    expect(known({}, "?draft=1180")).toBe(true);
    expect(known({}, "?a=b&paste=1180")).toBe(true);
    // A stranger may have chosen a look, and signing out leaves empty notes behind.
    expect(known({})).toBe(false);
    expect(known({ "ontheclock.theme.v1": "dark" })).toBe(false);
    expect(known({ [SIGNED_IN_NOTE]: "" })).toBe(false);
    expect(known({ "someone-elses-key": "1" }, "?from=reddit")).toBe(false);
    // Sent from the League page to see a league without an account: the front page's visit,
    // whatever that page left behind, so neither the mark nor the draft page's code.
    expect(
      attributes({ "ontheclock.league.sleeperUser": "me" }, "", false, "#peek=me").has(
        "data-known",
      ),
    ).toBe(false);
    expect(asked).toEqual([]);
    expect(
      attributes({ "ontheclock.league.sleeperUser": "me" }, "", false, "#peek=").has("data-known"),
    ).toBe(true);
  });

  it("keeps the front page on /app/ for someone who only tried things, as the page does", () => {
    const front = (key: string) => attributes({ [key]: "x" }, "", false, "", null, "/app/");
    for (const key of [...SAVED_LEAGUE_KEYS, "ontheclock.opened.v1"]) {
      const held = new Map([[key, "x"]]);
      const store = { getItem: (name: string) => held.get(name) ?? null, setItem: () => undefined };
      expect(front(key).has("data-known"), key).toBe(!isStranger(store, ""));
    }
  });

  it("asks for the draft page's code at once, but never for a stranger", () => {
    attributes({ "ontheclock.dashboard.v1": "{}" });
    expect(asked).toEqual(["assets/a.js", "assets/b.js"]);
    attributes({ "ontheclock.theme.v1": "dark" });
    expect(asked).toEqual([]);
  });

  it("goes inline right after the character set, first in the head", () => {
    const page = withThemeInit(
      '<html><head><meta charset="utf-8" /><title>x</title></head></html>',
    );
    expect(page).toContain(`<meta charset="utf-8" />\n<script>${script}</script><title>`);
    expect(page.match(/<script>/g)?.length).toBe(1);
  });

  it("calls the fade between pages off for a draft, and never counts that as a fault (#1503)", () => {
    const into = (search: string, pathname: string, practice: string | null) => {
      const calls: string[] = [];
      const place = { search, pathname, hash: "" };
      const kept = { getItem: (k: string) => (k === "ontheclock.practice.v1" ? practice : null) };
      // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the repo's own file
      new Function("localStorage", "document", "location", "history", script)(
        kept,
        { documentElement: { setAttribute: () => undefined, removeAttribute: () => undefined } },
        place,
        {},
      );
      const page = globalThis as { onpagereveal?: (event: unknown) => void };
      const ready = { catch: () => calls.push("quiet") };
      const finished = Promise.resolve();
      page.onpagereveal?.({
        viewTransition: { ready, finished, skipTransition: () => calls.push("off") },
      });
      page.onpagereveal?.({ viewTransition: null });
      delete page.onpagereveal;
      return calls;
    };
    expect(into("?draft=12", "/app/", null)).toEqual(["quiet", "off"]);
    expect(into("", "/app/practice/", "{}")).toEqual(["quiet", "off"]);
    expect(into("", "/app/practice/", null)).toEqual(["quiet"]);
    expect(into("", "/app/league/", "{}")).toEqual(["quiet"]);
  });

  it("names the bottom bar only while a page fade runs, so it can be glass at rest", async () => {
    const marks: string[] = [];
    const root = {
      setAttribute: (name: string) => name === "data-fading" && marks.push("on"),
      removeAttribute: (name: string) => name === "data-fading" && marks.push("off"),
    };
    // eslint-disable-next-line @typescript-eslint/no-implied-eval -- runs the repo's own file
    new Function("localStorage", "document", "location", "history", script)(
      { getItem: () => null, length: 0 },
      { documentElement: root },
      { search: "", pathname: "/app/league/", hash: "" },
      {},
    );
    const page = globalThis as {
      onpagereveal?: (event: unknown) => void;
      onpageswap?: (event: unknown) => void;
    };
    const fade = { ready: Promise.resolve(), finished: Promise.resolve() };
    page.onpageswap?.({ viewTransition: null });
    expect(marks).toEqual([]);
    page.onpageswap?.({ viewTransition: fade });
    expect(marks).toEqual(["on"]);
    // Back from the browser's page store without a fade: the mark left on leaving goes.
    page.onpagereveal?.({ viewTransition: null });
    expect(marks).toEqual(["on", "off"]);
    page.onpagereveal?.({ viewTransition: fade });
    await fade.finished;
    expect(marks).toEqual(["on", "off", "on", "off"]);
    delete page.onpagereveal;
    delete page.onpageswap;
  });

  it("is small", () => {
    // Room for leaving drafts out of the page fade, which only a script here can do (#1503).
    // And for naming the bottom bar only during that fade, so it blurs what is behind it.
    // And for the tabs of a league whose season is over, drawn before the page's code (#3175).
    // And for telling, on /app/ alone, who tried something without an account from who has one.
    expect(script.length).toBeLessThan(1600);
  });
});
