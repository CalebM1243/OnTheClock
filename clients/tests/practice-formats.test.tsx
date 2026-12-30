/** A league no practice draft can copy: no page offers one, and the Practice page offers a
 * draft that does start (#1566). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { cantCopy, offeredDraft } from "../src/practice/cant-copy";
import { DEFAULT_SETTINGS, type Client, type PracticeFetch } from "../src/practice/load";
import { SetupForm } from "../src/practice/Setup";
import { forgetAccountProbe } from "../src/site/account-probe";
import { canPractice } from "../src/site/can-practice";
import { DEFAULT_SETUP, type LeagueSetup } from "../src/site/league-setup";
import { loadReady, readyList, rememberFacts, rememberShape } from "../src/site/ready";
import { tapSpot } from "./spot-buttons";

const store = () => {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
};

describe("what a practice draft can copy", () => {
  it("is 8 to 16 teams and not dynasty, and yes while unknown", () => {
    for (const teams of [8, 12, 16]) expect(canPractice({ teams })).toBe(true);
    for (const teams of [7, 17, 18]) expect(canPractice({ teams })).toBe(false);
    expect(canPractice({ teams: 12, kind: "dynasty" })).toBe(false);
    expect(canPractice({ kind: "keeper" })).toBe(true);
    expect(canPractice(undefined)).toBe(true);
  });

  it("is kept with the league's real size, and a read that says less takes nothing away", () => {
    const storage = store();
    rememberShape(storage, "sleeper:1", { kind: "dynasty" });
    rememberFacts(storage, "sleeper:1", { dateMs: null, readAt: 1, drafted: false, teams: 18 });
    rememberFacts(storage, "sleeper:1", { dateMs: null, readAt: 2, drafted: false });
    rememberShape(storage, "sleeper:2", {});
    expect(loadReady(storage).shapes).toEqual({ "sleeper:1": { teams: 18, kind: "dynasty" } });
    expect(loadReady(storage).facts["sleeper:1"]).not.toHaveProperty("teams");
  });

  it("leaves the to-do list and its count", () => {
    const list = (shape?: { teams: number }) =>
      readyList({
        setup: DEFAULT_SETUP,
        facts: undefined,
        printed: undefined,
        practicedAt: undefined,
        shape,
        now: 0,
      }).items.map((item) => item.link?.href);
    expect(list({ teams: 12 })).toContain("/app/practice/");
    expect(list({ teams: 17 })).not.toContain("/app/practice/");
  });
});

describe("what the Practice page says of one", () => {
  // Any words: the page goes by the code.
  const DYNASTY = { detail: "Not this one, sorry.", code: "dynasty" };

  it("names the reason and offers a size that works", () => {
    expect(cantCopy(true, undefined, undefined)).toEqual({
      words: "Practice can't copy a dynasty league yet.",
      teams: 12,
    });
    expect(cantCopy(true, undefined, 10)?.teams).toBe(10);
    expect(cantCopy(false, 17, undefined)).toEqual({
      words: "Practice takes 8 to 16 teams. Yours has 17.",
      teams: 16,
    });
    expect(cantCopy(false, 6, undefined)?.teams).toBe(8);
    expect(cantCopy(false, 12, undefined)).toBeNull();
    expect(cantCopy(false, undefined, 18)).toBeNull();
    expect(offeredDraft({ ...DEFAULT_SETTINGS, slot: 17 }, 16, false).slot).toBeNull();
    expect(offeredDraft({ ...DEFAULT_SETTINGS, slot: 3 }, 16, false).slot).toBe(3);
  });

  beforeEach(() => {
    forgetAccountProbe();
    vi.stubGlobal("fetch", () => Promise.reject(new Error("offline")));
  });
  afterEach(() => {
    cleanup();
    vi.unstubAllGlobals();
  });

  const SLEEPER: LeagueSetup = {
    ...DEFAULT_SETUP,
    teams: 16,
    source: { kind: "sleeper", id: "100000001", name: "Sunday Crew" },
  };

  function open(status: number, body: unknown) {
    const posts: Record<string, unknown>[] = [];
    const fetch: PracticeFetch = (_url, init) => {
      if (init.method === "POST") {
        posts.push(JSON.parse(init.body ?? "{}") as Record<string, unknown>);
        return Promise.resolve({ status: 200, json: () => Promise.resolve({ draftId: "d" }) });
      }
      return Promise.resolve({ status, json: () => Promise.resolve(body) });
    };
    const api: Client = { fetch, baseUrl: "https://otc.example", token: "k" };
    render(<SetupForm api={api} setup={SLEEPER} onStarted={() => undefined} tab={null} />);
    return posts;
  }

  it.each([
    ["a dynasty league", 422, DYNASTY, "Practice can't copy a dynasty league yet.", 16],
    [
      "18 teams",
      200,
      {
        teams: Array.from({ length: 18 }, (_, i) => ({ teamId: `${i}`, name: `T${i}` })),
        defenders: 0,
      },
      "Practice takes 8 to 16 teams. Yours has 18.",
      16,
    ],
    [
      "6 teams",
      200,
      {
        teams: Array.from({ length: 6 }, (_, i) => ({ teamId: `${i}`, name: `T${i}` })),
        defenders: 0,
      },
      "Practice takes 8 to 16 teams. Yours has 6.",
      8,
    ],
  ])("starts a draft all the same for %s", async (_name, status, body, words, size) => {
    const posts = open(status, body);
    await waitFor(() => screen.getByText(words));
    expect(screen.queryByRole("button", { name: /Try again/ })).toBeNull();
    expect(screen.queryByLabelText("Which team is yours?")).toBeNull();
    const name = `Practice with your scoring and ${size} teams`;
    fireEvent.click(screen.getByRole("button", { name }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ teams: size, scoring: "ppr" });
    expect(posts[0]).not.toHaveProperty("sleeperLeague");
  });

  it("keeps entering every pick by hand for the offered draft", async () => {
    const posts = open(422, DYNASTY);
    await waitFor(() => screen.getByText("Practice can't copy a dynasty league yet."));
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    // Nobody said which spot: it is asked for, never taken to be the first.
    fireEvent.click(screen.getByRole("button", { name: "Choose your draft spot" }));
    expect(posts).toHaveLength(0);
    tapSpot(5);
    const name = "Practice with your scoring and 16 teams";
    fireEvent.click(screen.getByRole("button", { name }));
    await waitFor(() => expect(posts).toHaveLength(1));
    expect(posts[0]).toMatchObject({ mode: "byHand", draftType: "snake", teams: 16, slot: 5 });
  });

  it("offers it for a league already known to be dynasty, though the server gives no code", async () => {
    localStorage.setItem("ontheclock.league.kind.v1", JSON.stringify({ "100000001": "dynasty" }));
    const posts = open(422, { detail: "Not this one, sorry." });
    await waitFor(() => screen.getByText("Practice can't copy a dynasty league yet."));
    expect(screen.queryByRole("button", { name: /Try again/ })).toBeNull();
    expect(posts).toHaveLength(0);
    localStorage.clear();
  });
});
