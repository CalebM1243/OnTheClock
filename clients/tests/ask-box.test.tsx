/** The answer in the search box: when it is asked, whose it is, and what the keys do. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { keptLineup } from "../src/league/kept";
import { WAIT_MS, forgetAnswers } from "../src/site/Answer";
import { Jump } from "../src/site/Jump";
import { LEAGUE, askAnswer, lineup } from "./e2e/ask-fixture.mjs";

let asked: string[] = [];
/** Replies held back until let go, by a piece of their address. */
let held: Map<string, () => void>;
let hold: string | null = null;

beforeEach(() => {
  asked = [];
  held = new Map();
  hold = null;
  localStorage.clear();
  sessionStorage.clear();
  forgetAnswers();
  localStorage.setItem(
    "ontheclock.dashboard.v1",
    JSON.stringify({ token: "k".repeat(24), draftId: null, slots: {} }),
  );
  localStorage.setItem(
    "ontheclock.league.v1",
    JSON.stringify({ leagueId: LEAGUE, username: "someone", name: "Office League" }),
  );
  vi.stubGlobal("fetch", (input: RequestInfo | URL, init?: RequestInit) => {
    const url = new URL(input instanceof Request ? input.url : input, location.origin).href;
    const body = typeof init?.body === "string" ? init.body : null;
    if (!url.includes("/names")) asked.push(url);
    const reply = Response.json(askAnswer(url, body) ?? {});
    if (hold === null || !url.includes(hold)) return Promise.resolve(reply);
    return new Promise((done) => held.set(url, () => done(reply)));
  });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const type = (text: string): void => {
  fireEvent.input(field(), { target: { value: text } });
};
const field = () => screen.getByRole("combobox", { name: "Search or ask" });
const headline = (name: string) => screen.findByRole("heading", { name });
/** The names are in once a player is found by his. */
async function open(): Promise<void> {
  render(<Jump onGone={() => undefined} />);
  type("bijan");
  await screen.findByRole("option", { name: /Bijan Robinson/ });
}

describe("asking in the search box", () => {
  it("answers over the results, which stay", async () => {
    await open();
    type("who has bijan");
    await headline("Bijan Robinson is on Gridiron Gurus.");
    expect(screen.getByRole("listbox")).toBeTruthy();
  });

  it("asks once the typing stops, once, and not again for the same question", async () => {
    await open();
    for (const text of ["gibbs or bij", "gibbs or bijan", "Gibbs or Bijan?"]) type(text);
    expect(asked).toEqual([]);
    await headline("Too close to call: 0.5 points.");
    type("who has bijan");
    await headline("Bijan Robinson is on Gridiron Gurus.");
    type("gibbs or bijan");
    await headline("Too close to call: 0.5 points.");
    expect(asked.filter((url) => url.includes("/start"))).toHaveLength(1);
  });

  it("doesn't wait after Enter", async () => {
    await open();
    type("gibbs or bijan");
    await screen.findByRole("region", { name: "Answer" });
    const before = performance.now();
    fireEvent.keyDown(field(), { key: "Enter" });
    await waitFor(() => expect(asked).toHaveLength(1), { interval: 5 });
    expect(performance.now() - before).toBeLessThan(WAIT_MS);
  });

  it("throws away an answer that comes after another question", async () => {
    await open();
    hold = "/start";
    type("gibbs or bijan");
    await waitFor(() => expect(held.size).toBe(1));
    type("who has bijan");
    await headline("Bijan Robinson is on Gridiron Gurus.");
    held.forEach((letGo) => letGo());
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByText(/Too close to call/)).toBeNull();
  });

  it("shows the men asked about while the answer is on its way", async () => {
    await open();
    hold = "/start";
    type("gibbs or bijan");
    const answer = await screen.findByRole("region", { name: "Answer" });
    expect(answer.getAttribute("aria-busy")).toBe("true");
    expect(answer.querySelectorAll("li")).toHaveLength(2);
  });

  it("asks which of two men is meant, the person's own first", async () => {
    await open();
    type("gibbs or brown");
    await headline("Which Brown?");
    await waitFor(() =>
      expect(document.querySelector(".ot-ans-picks button")?.textContent).toBe("Chase Brown, CIN"),
    );
    expect(asked.some((url) => url.includes("/start"))).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Chase Brown, CIN" }));
    await headline("Start Jahmyr Gibbs.");
  });

  it("goes on to the results with the arrow keys", async () => {
    await open();
    type("is tuten free");
    await headline("Bhayshul Tuten is free in your league.");
    const selected = () =>
      screen.getAllByRole("option").filter((row) => row.getAttribute("aria-selected") === "true");
    expect(selected()).toHaveLength(0);
    fireEvent.keyDown(field(), { key: "ArrowDown" });
    expect(selected()).toHaveLength(1);
  });

  it("says nothing of its own to what is no question", async () => {
    await open();
    for (const text of ["waivers", "bijan zzz", "trade"]) {
      type(text);
      expect(screen.queryByRole("region", { name: "Answer" })).toBeNull();
    }
  });

  it("asks the next question at a tap, and gives the field the focus back", async () => {
    await open();
    type("gibbs");
    await headline("Jahmyr Gibbs: 19.4 points this week.");
    fireEvent.click(screen.getByRole("button", { name: "Best free RB" }));
    await headline("Best free running back: Bhayshul Tuten.");
    expect(document.activeElement).toBe(field());
  });

  it("offers questions about the person's own team while nothing is typed", async () => {
    const whose = { storage: localStorage, token: "k".repeat(24), platform: "sleeper" } as const;
    const kept = keptLineup({ ...whose, leagueId: LEAGUE, username: "someone" });
    kept.keep({ kind: "ok", lineup: lineup() }, Date.now());
    render(<Jump onGone={() => undefined} />);
    fireEvent.click(await screen.findByRole("button", { name: "Who do I play?" }));
    await headline("You play Gridiron Gurus in week 15.");
    expect(screen.queryByRole("group", { name: "Ask about your team" })).toBeNull();
  });

  it("asks the same of another league", async () => {
    localStorage.setItem("ontheclock.league.espn.v1", "4242");
    await open();
    type("who do i play");
    await headline("You play Gridiron Gurus in week 15.");
    const league = screen.getByRole<HTMLSelectElement>("combobox", { name: "League" });
    fireEvent.change(league, { target: { value: "espn 4242" } });
    await waitFor(() => expect(asked.some((url) => url.includes("/espn/leagues/4242"))).toBe(true));
    await headline("You play Gridiron Gurus in week 15.");
  });
});
