/** The try-a-draft page: edges no other test noticed when it was broken on purpose. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { AccountProbe } from "../src/site/account-probe";
import { TryApp } from "../src/try/TryApp";
import type { Board, Ending, Passed, Seen, TryFetch } from "../src/try/data";
import {
  behindWords,
  chanceWords,
  fateWords,
  guesses,
  sinceWords,
  whyOurs,
} from "../src/try/words";
import { answer, board, ending, PACK } from "./e2e/try-fixture.mjs";

const theirs = (path: string): Ending => ending(path) as Ending;
const names = (...all: string[]): Seen[] =>
  all.map((name, i) => ({ pickNo: i + 1, playerId: name, name, position: "RB", nflTeam: "SF" }));
const passed = (more: Partial<Passed>): Passed => ({
  playerId: "1",
  name: "Ash Barlow",
  position: "RB",
  nflTeam: "SF",
  chance: 0.4,
  takenAt: null,
  ...more,
});

/** Answers from the fixture; `held` waits until let go, `broken` fails while it is set. */
function server() {
  const asked: string[] = [];
  const state = { held: "", broken: "", letGo: (): void => undefined };
  const wait = new Promise<void>((resolve) => (state.letGo = resolve));
  const fetch: TryFetch = async (url) => {
    asked.push(url);
    const at = url.split("?")[0] ?? "";
    if (state.held !== "" && at.endsWith(state.held)) await wait;
    const code = state.broken !== "" && at.endsWith(state.broken) ? 503 : 200;
    const body = answer(url.split("?")[0] ?? "");
    return new Response(JSON.stringify(body), { status: body === null ? 404 : code });
  };
  return { asked, state, fetch };
}

const OUT: AccountProbe = {
  google: true,
  signedIn: false,
  signup: "invite",
  frontResults: false,
};

function open(fetch: TryFetch, account: Partial<AccountProbe> = {}): void {
  const probe = () => Promise.resolve({ ...OUT, ...account });
  render(<TryApp fetch={fetch} probe={probe} reducedMotion />);
}

const onClock = (round: number) => screen.findByText(new RegExp(`Round ${round}, pick \\d`));
const press = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));
const at = (query: string) => window.history.replaceState(null, "", `/app/try/${query}`);
const page = (): string => document.body.textContent ?? "";

beforeEach(() => {
  at("");
  window.scrollTo = () => undefined;
});
afterEach(cleanup);

describe("where a visit is", () => {
  it("keeps the newest step when Back overtakes a slow answer", async () => {
    const { state, fetch } = server();
    open(fetch);
    await onClock(1);
    state.held = "/0";
    press(/^Draft /);
    at("");
    fireEvent(window, new PopStateEvent("popstate"));
    await onClock(1);
    state.letGo();
    await new Promise((resolve) => setTimeout(resolve, 20));
    expect(screen.getByText(/Round 1, pick 6/)).toBeTruthy();
    expect(screen.queryByText(/Round 2/)).toBeNull();
  });

  it.each([
    ["theirs", "/1111"],
    ["ours", "/0000"],
  ])("asks for the result again when %s did not load, and keeps the place", async (_, broken) => {
    at(`?d=${PACK}.1111`);
    const { state, fetch } = server();
    state.broken = broken;
    open(fetch);
    await screen.findByText("We couldn't load the quick draft");
    state.broken = "";
    press(/Try again/);
    await screen.findByText("Your team is in");
    expect(location.search).toBe(`?d=${PACK}.1111`);
    expect([...document.querySelectorAll(".try-grade")].map((e) => e.textContent)).toEqual([
      "A+",
      "A",
    ]);
  });

  it("starts fresh when the result named is no longer there", async () => {
    at("?d=ffffffffffffffff.1111");
    open(server().fetch);
    await onClock(1);
    expect(screen.getByText(/That draft has expired/)).toBeTruthy();
    press(/^Draft /);
    await onClock(2);
    expect(screen.queryByText(/That draft has expired/)).toBeNull();
  });

  it("asks for ours once when theirs is ours", async () => {
    at(`?d=${PACK}.0000`);
    const { asked, fetch } = server();
    open(fetch);
    await screen.findByText("Your team is in");
    expect(asked.filter((url) => url.includes("/0000"))).toEqual([`/api/v1/try/${PACK}/0000`]);
  });
});

describe("what is read only to compare with", () => {
  it("is marked, and the person's own ending is not", async () => {
    at(`?d=${PACK}.1111`);
    const { asked, fetch } = server();
    open(fetch);
    await screen.findByText("Your team is in");
    expect(asked).toContain(`/api/v1/try/${PACK}/1111`);
    expect(asked).toContain(`/api/v1/try/${PACK}/0000?compare=1`);
  });
});

describe("the way on from the result", () => {
  it.each([
    ["signed in", { signedIn: true }, "Finish this draft"],
    ["on a server without Google", { google: false }, "Sign in and finish this draft"],
  ])("goes straight to practice when %s", async (_, account, label) => {
    at(`?d=${PACK}.0000`);
    open(server().fetch, account);
    const link = await waitFor(() => screen.getByRole("link", { name: label }));
    expect(link.getAttribute("href")).toBe(`/app/practice/?try=${PACK}.0000`);
  });

  it("says who may sign up only to somebody signed out", async () => {
    at(`?d=${PACK}.0000`);
    open(server().fetch);
    await waitFor(() => expect(page()).toContain("invite only for now"));
    cleanup();
    open(server().fetch, { signedIn: true });
    await screen.findByRole("link", { name: "Finish this draft" });
    expect(page()).not.toContain("invite only for now");
  });
});

describe("the words", () => {
  it("lists up to four names, and counts the rest past that", () => {
    expect(sinceWords(names("A"), true)).toBe("Before you: A went.");
    expect(sinceWords(names("A", "B"), false)).toBe("Since your last pick: A and B went.");
    expect(sinceWords(names("A", "B", "C", "D"), false)).toBe(
      "Since your last pick: A, B, C and D went.",
    );
    expect(sinceWords(names("A", "B", "C", "D", "E"), false)).toBe(
      "Since your last pick: A, B, C and 2 more went.",
    );
  });

  it("says how far behind ours a choice is", () => {
    expect(behindWords(null)).toBe("Next on other drafters' lists");
    expect(behindWords(0.4)).toBe("Level with our pick");
    expect(behindWords(1)).toBe("1 behind our pick");
  });

  it("says the chance of the playoffs, or games won in a league without them", () => {
    const base = theirs("0000");
    expect(chanceWords(base)).toBe("70% to make the playoffs");
    const none = { ...base, result: { ...base.result, playoffs: null } };
    expect(chanceWords(none)).toBe("60% of games won");
  });

  it("counts how long a player lasted from the turn he was passed on", () => {
    expect(fateWords({ passed: passed({}), at: 19 })).toBe("still there");
    expect(fateWords({ passed: passed({ takenAt: 20 }), at: 19 })).toBe("gone 1 pick later");
    expect(fateWords({ passed: passed({ takenAt: 24 }), at: 19 })).toBe("gone 5 picks later");
  });

  it("counts each guess from its own turn, three a turn", () => {
    const { top, rest } = guesses(theirs("0000"));
    const turns = [...top, ...rest].map((g) => g.at).sort((a, b) => a - b);
    expect(turns).toEqual([6, 6, 6, 19, 19, 19, 30, 30, 30, 43, 43, 43]);
  });

  it("says none held when every one was taken", () => {
    const base = theirs("0000");
    const gone = { ...base, passed: base.passed.map((p) => ({ ...p, takenAt: 60 })) };
    expect(guesses(gone).summary).toContain("None did.");
  });

  it("gives no reasons for a board with nobody on it", () => {
    const now = board("") as Board;
    expect(whyOurs(now).length).toBeGreaterThan(0);
    expect(whyOurs({ ...now, choices: [] })).toEqual([]);
  });

  it("shows a chance only where there is one", async () => {
    const full = board("") as Board;
    const bare = { ...full, choices: full.choices.map((c) => ({ ...c, stays: null })) };
    const show = async (shown: Board): Promise<number> => {
      const first = { ...(answer("/api/v1/try") as object), board: shown };
      open(() => Promise.resolve(new Response(JSON.stringify(first))));
      await onClock(1);
      const count = document.querySelectorAll(".try-odds").length;
      cleanup();
      return count;
    };
    expect(await show(full)).toBe(4);
    expect(await show(bare)).toBe(0);
  });
});
