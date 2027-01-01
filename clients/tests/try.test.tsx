/** The try-a-draft page (issue #1186), on a small made-up pack. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { TryApp } from "../src/try/TryApp";
import { BETWEEN_MS } from "../src/try/Between";
import { placeFrom, type Ending, type TryFetch } from "../src/try/data";
import { guesses, numbersWords, sinceWords, turnPick, verdict } from "../src/try/words";
import { answer, ending, PACK } from "./e2e/try-fixture.mjs";

const theirs = (path: string): Ending => ending(path) as Ending;

/** The server: the fixture's answers, or a status in its place. */
function server(status: (url: string) => number = () => 200) {
  const asked: string[] = [];
  const fetch: TryFetch = (url) => {
    asked.push(url);
    const body = answer(url.split("?")[0] ?? "");
    const code = body === null ? 404 : status(url);
    return Promise.resolve(new Response(JSON.stringify(body), { status: code }));
  };
  return { asked, fetch };
}

function open(fetch: TryFetch, more: { reducedMotion?: boolean; google?: boolean } = {}) {
  const probe = () =>
    Promise.resolve({
      google: more.google ?? false,
      signedIn: false,
      signup: "invite" as const,
      frontResults: false,
    });
  return render(<TryApp fetch={fetch} probe={probe} reducedMotion={more.reducedMotion ?? true} />);
}

const onClock = (round: number) => screen.findByText(new RegExp(`Round ${round}, pick \\d`));
const press = (name: RegExp) => fireEvent.click(screen.getByRole("button", { name }));

async function fourPicks(choice: RegExp[] = []): Promise<void> {
  for (let turn = 0; turn < 4; turn += 1) {
    await onClock(turn + 1);
    press(choice[turn] ?? /^Draft /);
  }
  await screen.findByText("Your team is in");
}

beforeEach(() => {
  window.history.replaceState(null, "", "/app/try/");
  localStorage.clear();
  window.scrollTo = () => undefined;
});
afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("a turn", () => {
  it("opens on the first board, ours first with its reasons, then the other three", async () => {
    open(server().fetch);
    const heading = await onClock(1);
    expect(heading.textContent).toBe("Round 1, pick 6. Take your time.");
    expect(screen.getByRole("button", { name: "Draft Ash Barlow" })).toBeTruthy();
    expect(document.body.textContent).toContain("Only 13% likely to last to 2.07");
    expect(document.body.textContent).toContain("12 behind our pick");
    expect(document.body.textContent).toContain("36 behind our pick");
    expect(document.body.textContent).toContain("Player numbers from 22 August.");
    expect(document.body.textContent).not.toContain("Last season's numbers");
    // Pictures wherever a player is listed.
    expect(document.querySelectorAll(".op-pic").length).toBe(4);
  });

  it("shows the team so far and keeps the place in the address", async () => {
    open(server().fetch);
    await onClock(1);
    press(/Ben Cardwell/);
    await onClock(2);
    expect(location.search).toBe(`?d=${PACK}.1`);
    expect(document.querySelector(".try-team")?.textContent).toContain("Ben Cardwell");
    expect(document.activeElement?.textContent).toContain("Round 2, pick 7");
  });

  it("goes back a turn with Back", async () => {
    open(server().fetch);
    await onClock(1);
    press(/^Draft /);
    await onClock(2);
    window.history.replaceState(null, "", "/app/try/");
    fireEvent(window, new PopStateEvent("popstate"));
    await onClock(1);
  });

  it("opens where the address says, as after a reload", async () => {
    window.history.replaceState(null, "", `/app/try/?d=${PACK}.00`);
    const { asked, fetch } = server();
    open(fetch);
    await onClock(3);
    expect(asked).toContain(`/api/v1/try/${PACK}/00`);
    await screen.findByText(/Player numbers from 22 August/);
  });

  it("starts fresh when the address names a draft the server no longer has", async () => {
    window.history.replaceState(null, "", "/app/try/?d=ffffffffffffffff.00");
    open(server().fetch);
    await onClock(1);
    expect(location.search).toBe("");
    expect(screen.getByText(/That draft has expired/)).toBeTruthy();
  });

  it("shows the other teams' picks first, and any press skips them", async () => {
    open(server().fetch, { reducedMotion: false });
    await onClock(1);
    press(/^Draft /);
    await screen.findByText("The other teams are picking");
    fireEvent.click(document.body);
    await onClock(2);
    expect(screen.queryByText("The other teams are picking")).toBeNull();
  });

  it("moves on by itself after about two seconds", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    open(server().fetch, { reducedMotion: false });
    await onClock(1);
    press(/^Draft /);
    await screen.findByText("The other teams are picking");
    await vi.advanceTimersByTimeAsync(BETWEEN_MS + 500);
    await onClock(2);
  });
});

describe("the end", () => {
  it.each([
    [[] as RegExp[], "You matched our picks", "A"],
    [[/Ben Cardwell/], "You beat our picks", "A+"],
    [[/Cal Danvers/], "", "B+"],
  ])("says how theirs compares (%#)", async (choices, said, grade) => {
    open(server().fetch);
    await fourPicks(choices);
    const text = document.body.textContent ?? "";
    for (const words of ["You matched our picks", "You beat our picks"])
      expect(text.includes(words)).toBe(words === said);
    expect([...document.querySelectorAll(".try-grade")].map((e) => e.textContent)).toEqual([
      grade,
      "A",
    ]);
    expect(text).toContain("The computer filled your last 11 rounds.");
    expect(text).not.toMatch(/projected points|\b0 points/i);
    expect(localStorage.length).toBe(0);
    expect(document.cookie).toBe("");
  });

  it("offers sign-in, the real league and another go", async () => {
    open(server().fetch, { google: true });
    await fourPicks();
    const signIn = screen.getByRole("link", { name: "Sign in and finish this draft" });
    const next = encodeURIComponent(`/app/practice/?try=${PACK}.0000`);
    expect(signIn.getAttribute("href")).toBe(`/auth/google/start?next=${next}&tried=1`);
    expect(screen.getByRole("link", { name: /real league/ }).getAttribute("href")).toBe("/app/");
    press(/Try again/);
    await onClock(1);
    expect(location.search).toBe("");
  });
});

describe("when something is wrong", () => {
  it("rests when there is no pack or the switch is off", async () => {
    open(server(() => 404).fetch);
    await screen.findByText("The quick draft is resting");
    expect(screen.getByRole("link", { name: "Sign in to practice" })).toBeTruthy();
  });

  it("keeps the place when a board doesn't load", async () => {
    let fail = true;
    open(server((url) => (fail && url.endsWith("/0") ? 503 : 200)).fetch);
    await onClock(1);
    press(/^Draft /);
    await screen.findByText("We couldn't load the quick draft");
    fail = false;
    press(/Try again/);
    await onClock(2);
    await waitFor(() => expect(location.search).toBe(`?d=${PACK}.0`));
  });
});

describe("the words", () => {
  it("picks the three guesses with the highest chance, whatever happened", () => {
    const found = guesses(theirs("0000"));
    expect(found.top.map((g) => g.passed.chance)).toEqual([0.4, 0.4, 0.4]);
    expect(found.rest.length).toBe(9);
    expect(found.summary).toBe(
      "You passed on 12 players. We expected about 3 to last to your next pick. 1 did.",
    );
  });

  it("knows the picks of spot 6 in 12", () => {
    expect([0, 1, 2, 3, 4].map(turnPick)).toEqual([6, 19, 30, 43, 54]);
  });

  it("compares by grade, then by the chance as shown", () => {
    const base = theirs("0000");
    const with_ = (playoffs: number): Ending => ({
      ...base,
      result: { ...base.result, playoffs },
    });
    expect(verdict(with_(0.704), base)).toBe("You matched our picks");
    expect(verdict(with_(0.72), base)).toBe("You beat our picks");
    expect(verdict(with_(0.6), base)).toBe("");
  });

  it("reads the rest", () => {
    expect(numbersWords(null)).toBe("");
    expect(sinceWords([], true)).toBe("");
    expect(placeFrom("?d=zz.1")).toBeNull();
    expect(placeFrom(`?d=${PACK}.45`)).toBeNull();
  });
});
