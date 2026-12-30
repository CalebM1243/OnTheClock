/** The saved league is cleared on sign out and when a different key replaces the saved one. */
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { loadRemembered, saveRemembered } from "../src/dashboard/remembered";
import { LATELY_PAGES_KEY } from "../src/site/lately-pages";
import { clearSavedLeague, FRONT_PEEK_KEY, SAVED_LEAGUE_KEYS } from "../src/site/saved-league";

class Memory {
  data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const filled = (): Memory => {
  const store = new Memory();
  for (const key of SAVED_LEAGUE_KEYS) store.setItem(key, "x");
  return store;
};
const saved = (token: string) => ({ token, draftId: null, slots: {} });

describe("clearSavedLeague", () => {
  it("removes every league key and nothing else", () => {
    const store = filled();
    store.setItem("ontheclock.dashboard.v1", "keep");
    clearSavedLeague(store);
    expect(SAVED_LEAGUE_KEYS.every((k) => store.getItem(k) === null)).toBe(true);
    expect(store.getItem("ontheclock.dashboard.v1")).toBe("keep");
  });

  it("blanks the keys on a store that can't remove, and never throws", () => {
    const plain = {
      data: new Map<string, string>(),
      getItem: (k: string) => plain.data.get(k) ?? null,
      setItem: (k: string, v: string) => void plain.data.set(k, v),
    };
    plain.setItem("ontheclock.setup.v1", "x");
    clearSavedLeague(plain);
    expect(plain.getItem("ontheclock.setup.v1")).toBe("");
    const broken = {
      getItem: () => null,
      setItem: () => {
        throw new Error("full");
      },
    };
    expect(() => clearSavedLeague(broken)).not.toThrow();
  });
});

describe("saving a key", () => {
  it("clears the saved league when a different key replaces the saved one", () => {
    const store = filled();
    saveRemembered(store, saved("key-a"));
    store.setItem("ontheclock.setup.v1", "A's league");
    saveRemembered(store, saved("key-b"));
    expect(store.getItem("ontheclock.setup.v1")).toBeNull();
    expect(loadRemembered(store).token).toBe("key-b");
  });

  it("clears nothing when the same key is saved again, or when there was no key before", () => {
    const store = new Memory();
    saveRemembered(store, saved(""));
    store.setItem("ontheclock.setup.v1", "kept");
    saveRemembered(store, saved("key-a")); // the first key: nothing was tied to another
    saveRemembered(store, { ...saved("key-a"), draftId: "123" });
    expect(store.getItem("ontheclock.setup.v1")).toBe("kept");
  });

  it("clears nothing when no key is saved, as when a signed-in person follows a draft", () => {
    const store = new Memory();
    saveRemembered(store, saved("key-a"));
    store.setItem("ontheclock.setup.v1", "kept");
    saveRemembered(store, saved(""));
    expect(store.getItem("ontheclock.setup.v1")).toBe("kept");
  });
});

/** Kept on purpose: not part of a league (the key, the practice list, and the colour choice, which
 * stays on this device when someone signs out, #1168). The form's own choices kept through a
 * sign-in are in the tab's session storage, gone when it closes. */
const KEPT = [
  // Pages pinned on this device (#2536).
  "ontheclock.pinned.v1",
  // Sleeper's public list of players (#2236).
  "ontheclock.host.players.v1",
  "ontheclock.dashboard.v1",
  "ontheclock.practice.v1",
  "ontheclock.practice.hand.v1",
  "ontheclock.practice.before-sign-in.v1",
  "ontheclock.theme.v1",
  // How large the person made the window that keeps on top.
  "ontheclock.ontop.v1",
  "ontheclock.front.signedin.v1",
  // Whether the account has used the extension: cleared on sign-out, not with a league.
  "ontheclock.front.extension.v1",
  // When What's new was last opened: about the site, not a league (#1349).
  "ontheclock.whatsnew.v1",
  // How many times a person was forgotten here: other windows compare it.
  "ontheclock.forgotten.v1",
];
/** Addresses of the pages opened lately, for Everything (#2223): no league in them. */
KEPT.push("ontheclock.opened.v1");
/** The half-made trade, in the tab's own store: cleared on sign-out, ids only (#2975). */
KEPT.push("ontheclock.league.trade.v1");
/** A draft of a past year against the computer, in the tab's own store (#3108). */
KEPT.push("ontheclock.past-year.v1");
/** How many broken-page reports left this browser today (#1345): a date and a count. */
KEPT.push("ontheclock.pageErrors.v1");

/** A choice about share pictures on this device, not part of a league (#1179). */
KEPT.push("ontheclock.share.leave-out.v1");
/** Whether this device buzzes or sounds on a turn is about the device, not a league (#1346). */
KEPT.push("ontheclock.turnsignal.v1");
/** "Not now" on the keep-it-on-your-phone card is about the phone, not the league (#1192). */
KEPT.push("ontheclock.add-to-phone.v1");
/** Which voice the week recap is read in: about the page, not a league (#1106). */
KEPT.push("ontheclock.recap-voice");
/** List or side by side on the Board: a view choice (#2954). */
KEPT.push("ontheclock.board.side.v1");
// Whether the average picks had moves to show (#3155): about the Board, not a league.
KEPT.push("ontheclock.board.movers.v1");
/** Which order the Board page lists players in: a view choice, not a league. */
KEPT.push("ontheclock.board.order.v1", "ontheclock.board.kind.v1");
/** How often each set of names was drawn (fingerprints only): signing out doesn't reset it.
 * The teams themselves are forgotten with the league, without being one of its keys. */
KEPT.push("ontheclock.draft-order.counts.v1", "ontheclock.draft-order.v1");
/** The number on the app's icon: forgetting a league empties its jobs (site/app-badge.ts),
 * and what stays is this device's switch. */
KEPT.push("ontheclock.badge.v1");
/** Whether this device's draft TV sounds a pick is about the device (#2717). */
KEPT.push("ontheclock.tvsound.v1");

/** Starred team names: the person's own list on this device, like a bookmark (#2235). */
KEPT.push("ontheclock.teamnames.v1");

/** Who is it? results (#2880): a game's guesses and streak, not account data. */
KEPT.push("ontheclock.whoisit.v1");

function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const path = join(dir, name);
    if (statSync(path).isDirectory()) return sources(path);
    return /\.tsx?$/.test(name) ? [path] : [];
  });
}

describe("every saved key", () => {
  it("is either cleared with the league or kept on purpose", () => {
    const used = new Set<string>();
    for (const file of sources("src")) {
      for (const hit of readFileSync(file, "utf8").matchAll(
        /"(ontheclock\.(?:[A-Za-z.-]+\.v\d+|league\.sleeperUser))"/g,
      )) {
        used.add(hit[1] ?? "");
      }
    }
    // The front page's found name is forgotten with the league without being one of its keys.
    const known = new Set([...SAVED_LEAGUE_KEYS, FRONT_PEEK_KEY, LATELY_PAGES_KEY, ...KEPT]);
    expect([...used].filter((key) => !known.has(key))).toEqual([]);
    expect(SAVED_LEAGUE_KEYS.filter((key) => !used.has(key))).toEqual([]);
  });
});
