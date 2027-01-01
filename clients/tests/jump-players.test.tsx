import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { Jump } from "../src/site/Jump";
import { hisPage, rowsFor } from "../src/site/jump-players";
import { NAMES_KEY, loadNames } from "../src/site/load-names";
import { nameFinder, type NameRow } from "../src/site/find-names";
import { forgetOpened, openedLately, rememberOpened, type Opened } from "../src/site/lately";
import { forgetOnDevice } from "../src/site/sign-out";

const ROWS: readonly NameRow[] = [
  ["1", "Ja'Marr Chase", "WR", "CIN"],
  ["2", "Chase Brown", "RB", "CIN"],
  ["3", "Lineu Smith", "TE", "DAL"],
];
const HIM: Opened = {
  playerId: "1",
  name: "Ja'Marr Chase",
  position: "WR",
  team: "CIN",
  platform: "sleeper",
};
const chooseSleeper = (): void => {
  localStorage.setItem("ontheclock.league.platform.v1", "sleeper");
  localStorage.setItem(
    "ontheclock.league.v1",
    JSON.stringify({ leagueId: "123456789012345678", username: "casey" }),
  );
};
const answer = (players: unknown): typeof fetch =>
  vi.fn(() => Promise.resolve(new Response(JSON.stringify({ players }), { status: 200 })));

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe("opened lately", () => {
  it("keeps five, newest first, each once", () => {
    for (const id of ["1", "2", "3", "4", "5", "6", "2"]) {
      rememberOpened(localStorage, { ...HIM, playerId: id });
    }
    expect(openedLately(localStorage).map((p) => p.playerId)).toEqual(["2", "6", "5", "4", "3"]);
  });

  it("is cleared by hand and at sign-out, and survives damaged storage", () => {
    rememberOpened(localStorage, HIM);
    forgetOpened(localStorage);
    expect(openedLately(localStorage)).toEqual([]);
    rememberOpened(localStorage, HIM);
    forgetOnDevice(localStorage);
    expect(openedLately(localStorage)).toEqual([]);
    localStorage.setItem("ontheclock.search.lately.v1", "{not json");
    expect(openedLately(localStorage)).toEqual([]);
  });
});

describe("the list of names", () => {
  it("is read once a day", async () => {
    const send = answer(ROWS);
    expect(await loadNames(localStorage, send, 1000)).toEqual(ROWS);
    expect(await loadNames(localStorage, send, 2000)).toEqual(ROWS);
    expect(send).toHaveBeenCalledTimes(1);
    await loadNames(localStorage, send, 1000 + 25 * 3_600_000);
    expect(send).toHaveBeenCalledTimes(2);
    expect(localStorage.getItem(NAMES_KEY)).toContain("Chase");
  });

  it("is nothing when refused, offline or not a list", async () => {
    const refused = vi.fn(() => Promise.resolve(new Response("", { status: 401 })));
    const offline = vi.fn(() => Promise.reject(new TypeError("offline")));
    expect(await loadNames(localStorage, refused)).toBeNull();
    expect(await loadNames(localStorage, offline)).toBeNull();
    expect(await loadNames(localStorage, answer("no"))).toBeNull();
  });
});

describe("a player's row", () => {
  it("goes to his page in the chosen league, and to the look-up otherwise", () => {
    const lookUp = "/app/league/#player/Ja'Marr%20Chase";
    expect(hisPage(HIM, localStorage)).toBe(lookUp);
    chooseSleeper();
    expect(hisPage(HIM, localStorage)).toBe("/app/league/#waivers/p/1");
    expect(hisPage({ ...HIM, platform: "espn" }, localStorage)).toBe(lookUp);
    localStorage.setItem("ontheclock.league.platform.v1", "espn");
    expect(hisPage(HIM, localStorage)).toBe(lookUp);
    expect(hisPage({ ...HIM, platform: "espn" }, localStorage)).toBe("/app/league/#waivers/p/1");
  });

  it("stands below a place only where a whole word of its name was typed", () => {
    const find = nameFinder(ROWS);
    const labels = (typed: string): readonly string[] =>
      rowsFor({ typed, grades: false, find, lately: [], store: localStorage }).map((r) => r.label);
    expect(labels("chase")).toEqual(["Ja'Marr Chase", "Chase Brown"]);
    expect(labels("lineup")[0]).toBe("Lineup");
    expect(labels("line")[0]).toBe("Lineu Smith");
    expect(labels("line")).toContain("Lineup");
  });
});

describe("the box", () => {
  const box = (): HTMLInputElement => screen.getByRole("combobox");

  it("lists players as they are typed and says how many", async () => {
    vi.stubGlobal("fetch", answer(ROWS));
    render(<Jump onGone={() => undefined} />);
    fireEvent.input(box(), { target: { value: "chase" } });
    await waitFor(() => expect(screen.getByText("Chase Brown")).toBeTruthy());
    expect(screen.getByText("2 players found")).toBeTruthy();
    expect(screen.queryByText(/Look up/)).toBeNull();
  });

  it("offers who was opened lately, and clears them", () => {
    vi.stubGlobal("fetch", answer([]));
    rememberOpened(localStorage, HIM);
    render(<Jump onGone={() => undefined} />);
    expect(screen.getByText("Opened lately")).toBeTruthy();
    fireEvent.click(screen.getByText("Clear opened lately"));
    expect(screen.queryByText("Ja'Marr Chase")).toBeNull();
    expect(openedLately(localStorage)).toEqual([]);
  });
});
