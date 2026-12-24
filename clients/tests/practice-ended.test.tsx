import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import type { PracticeFetch, PracticeState } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);

const BASE = "https://otc.example";
const DRAFT = `practice-${"ab12".repeat(8)}`;
const OTHER = `practice-${"cd34".repeat(8)}`;
const PLAYERS = [
  { playerId: "9509", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2 },
];
const NO_CHANNEL = () => ({
  start: () => undefined,
  stop: () => undefined,
  retry: () => undefined,
});

let scrolled = vi.fn();
beforeEach(() => {
  scrolled = vi.fn();
  window.scrollTo = scrolled;
});

function store(): TextStore {
  const data: Record<string, string> = {};
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

function state(draftId = DRAFT, picksMade = 2): PracticeState {
  return {
    draftId,
    slot: 3,
    managerId: "m3",
    teams: 8,
    rounds: 15,
    picksMade,
    totalPicks: 120,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
    clockTeam: "You",
    recent: [],
    mine: [],
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
  };
}

type Seen = { url: string; method: string; body?: string };
type Answer = { status: number; body?: unknown };

function server(answer: (seen: Seen) => Answer): { fetch: PracticeFetch; seen: Seen[] } {
  const seen: Seen[] = [];
  const fetch: PracticeFetch = (url, init) => {
    const one: Seen = { url, method: init.method ?? "GET" };
    if (init.body !== undefined) one.body = init.body;
    seen.push(one);
    const a = answer(one);
    return Promise.resolve({ status: a.status, json: () => Promise.resolve(a.body) });
  };
  return { fetch, seen };
}

function app(fetch: PracticeFetch): void {
  render(
    <PracticeApp serverUrl={BASE} storage={store()} fetch={fetch} createClient={NO_CHANNEL} />,
  );
}

const START = { name: "Start the practice draft" };

describe("a practice draft the server no longer has", () => {
  it("shows one card with one way on, and starts again with the same settings", async () => {
    let started = 0;
    const { fetch, seen } = server((one) => {
      if (one.url.endsWith("/pick")) return { status: 404, body: { detail: "gone" } };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      if (one.method === "POST")
        return { status: 201, body: state(started++ === 0 ? DRAFT : OTHER) };
      return { status: 200, body: {} };
    });
    app(fetch);
    fireEvent.click(screen.getByRole("button", START));
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    await screen.findByText("This practice draft has ended");
    expect(screen.queryByText(/on the clock/i)).toBeNull();
    expect(screen.queryByRole("button", { name: /^Draft / })).toBeNull();
    expect(screen.getAllByRole("button", { name: "Start a new one" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Start a new one" }));
    await waitFor(() => expect(screen.queryByText("This practice draft has ended")).toBeNull());
    const starts = seen.filter((s) => s.method === "POST" && !s.url.endsWith("/pick"));
    expect(starts).toHaveLength(2);
    expect(starts[1]?.body).toBe(starts[0]?.body);
    expect(screen.getByText(/You're on the clock/)).toBeTruthy();
  });

  // The page started a draft, it ended, and the next start is refused: the card is not a dead end.
  async function endedThenRefused(second: Answer): Promise<void> {
    let starts = 0;
    const { fetch } = server((one) => {
      if (one.url.endsWith("/pick")) return { status: 404, body: { detail: "gone" } };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      if (one.method === "POST") return starts++ === 0 ? { status: 201, body: state() } : second;
      return { status: 200, body: { ended: 2 } };
    });
    app(fetch);
    fireEvent.click(screen.getByRole("button", START));
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start a new one" }));
  }

  it("offers to end by-hand drafts when they are why the new start is refused", async () => {
    await endedThenRefused({ status: 409, body: { detail: "a draft you are entering by hand" } });
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    expect(screen.getByRole("button", { name: "Change the settings" })).toBeTruthy();
  });

  it("shows the access key box when the key is refused", async () => {
    await endedThenRefused({ status: 401, body: { detail: "Invalid key" } });
    await screen.findByLabelText("Access key");
  });

  it("offers the settings when these settings can't start any more", async () => {
    await endedThenRefused({ status: 422, body: { detail: "that league's draft is over" } });
    await screen.findByText("that league's draft is over");
    fireEvent.click(screen.getByRole("button", { name: "Change the settings" }));
    await screen.findByRole("button", START);
  });

  it("offers the settings when it has none to start from", async () => {
    const { fetch } = server((one) => {
      if (one.url.endsWith("/pick")) return { status: 404, body: {} };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      return { status: 200, body: state() };
    });
    const kept = store();
    kept.setItem("ontheclock.practice.v1", DRAFT);
    render(<PracticeApp serverUrl={BASE} storage={kept} fetch={fetch} createClient={NO_CHANNEL} />);
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    fireEvent.click(await screen.findByRole("button", { name: "Start a new one" }));
    await screen.findByRole("button", START);
  });
});

describe("a new draft opens at the top of the page", () => {
  it("scrolls once when it opens and never again on a pick", async () => {
    let picks = 0;
    const { fetch } = server((one) => {
      if (one.url.endsWith("/pick")) return { status: 200, body: state(DRAFT, 3 + picks++) };
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      return { status: 201, body: state() };
    });
    app(fetch);
    expect(scrolled).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", START));
    fireEvent.click(await screen.findByRole("button", { name: "Draft Ja'Marr Chase" }));
    await waitFor(() => expect(picks).toBe(1));
    await new Promise((r) => setTimeout(r, 20));
    expect(scrolled).toHaveBeenCalledTimes(1);
    expect(scrolled).toHaveBeenCalledWith(0, 0);
  });
});

describe("drafts entered by hand in the way", () => {
  it("ends them after asking, then starts the practice draft", async () => {
    let ended = false;
    const { fetch, seen } = server((one) => {
      if (one.method === "DELETE") {
        ended = true;
        return { status: 200, body: { ended: 2 } };
      }
      if (one.url.includes("/players")) return { status: 200, body: { players: PLAYERS } };
      return ended
        ? { status: 201, body: state() }
        : { status: 409, body: { detail: "a draft you are entering by hand is still open" } };
    });
    app(fetch);
    fireEvent.click(screen.getByRole("button", START));
    await screen.findByRole("group", { name: "End your by-hand drafts" });
    expect(seen.some((s) => s.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Yes, end them and start" }));
    await screen.findByText(/You're on the clock/);
    expect(seen.find((s) => s.method === "DELETE")?.url).toBe(`${BASE}/api/v1/practice/by-hand`);
  });

  it("keeps them when the person says so", async () => {
    const { fetch, seen } = server(() => ({ status: 409, body: { detail: "by hand is open" } }));
    app(fetch);
    fireEvent.click(screen.getByRole("button", START));
    fireEvent.click(await screen.findByRole("button", { name: "Keep them" }));
    expect(screen.queryByRole("group", { name: "End your by-hand drafts" })).toBeNull();
    expect(seen.some((s) => s.method === "DELETE")).toBe(false);
  });
});
