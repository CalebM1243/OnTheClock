import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { PracticeApp } from "../src/practice/PracticeApp";
import { carryOverAsk, type PracticeFetch, type PracticeState } from "../src/practice/load";

afterEach(cleanup);

const BASE = "https://otc.example";
const FEED = `espn-${"ab12".repeat(8)}`;
const NEW = `practice-${"ef56".repeat(8)}`;
const OLD = `practice-${"cd34".repeat(8)}`;

function memory(start: Record<string, string> = {}): TextStore & { data: Record<string, string> } {
  const data = { ...start };
  return {
    data,
    getItem: (key) => data[key] ?? null,
    setItem: (key, value) => {
      data[key] = value;
    },
  };
}

const CARRIED = {
  draftId: NEW,
  slot: 3,
  managerId: "m3",
  teams: 10,
  rounds: 15,
  picksMade: 77,
  totalPicks: 150,
  complete: false,
  yourTurn: false,
  clock: { pickNo: 78, round: 8, roundPick: 8, slot: 3, managerId: "m3" },
  clockTeam: "Team 3",
  recent: [],
  mine: [],
  leaguemates: [],
  notes: [],
  auction: null,
  byHand: true,
  entered: Array.from({ length: 77 }, (_, n) => String(5000 + n)),
  canUndo: true,
} as unknown as PracticeState;

type Call = { url: string; method: string; body?: string };

function server(answer: { status: number; body: unknown }): {
  fetch: PracticeFetch;
  calls: Call[];
} {
  const calls: Call[] = [];
  const fetch: PracticeFetch = (url, init) => {
    calls.push({ url, method: init.method ?? "GET", ...(init.body ? { body: init.body } : {}) });
    const path = new URL(url).pathname;
    if (path.endsWith("/from-draft")) {
      return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
    }
    if (path.endsWith("/players")) {
      return Promise.resolve({ status: 200, json: () => Promise.resolve({ players: [] }) });
    }
    if (path.endsWith(NEW) || path.endsWith(OLD)) {
      return Promise.resolve({ status: 200, json: () => Promise.resolve(CARRIED) });
    }
    return Promise.resolve({ status: 404, json: () => Promise.resolve({ detail: "no" }) });
  };
  return { fetch, calls };
}

const noChannel = (): { start(): void; stop(): void; retry(): void } => ({
  start: () => undefined,
  stop: () => undefined,
  retry: () => undefined,
});

function open(storage: TextStore, fetch: PracticeFetch, search: string, onCarried = vi.fn()) {
  render(
    <PracticeApp
      serverUrl={BASE}
      storage={storage}
      fetch={fetch}
      search={search}
      onCarried={onCarried}
      createClient={noChannel}
    />,
  );
  return onCarried;
}

describe("the ask to go on by hand", () => {
  it("is read from the address, and only when it is well formed", () => {
    expect(carryOverAsk("?from=1180000000000000990&slot=3")).toEqual({
      from: "1180000000000000990",
      slot: 3,
    });
    expect(carryOverAsk(`?from=${FEED}&slot=12`)).toEqual({ from: FEED, slot: 12 });
    for (const bad of [
      "",
      "?from=abc&slot=3",
      `?from=${FEED}`,
      `?from=${FEED}&slot=0`,
      "?slot=3",
    ]) {
      expect(carryOverAsk(bad)).toBeNull();
    }
    expect(carryOverAsk(`?from=${FEED}&slot=65`)).toBeNull();
  });
});

describe("the Practice page carrying a followed draft over", () => {
  it("starts the by-hand draft from the ask and shows it with its picks, typing none", async () => {
    const { fetch, calls } = server({ status: 201, body: CARRIED });
    const storage = memory({ "ontheclock.practice.v1": OLD });
    const carried = open(storage, fetch, `?from=${FEED}&slot=3`);
    await screen.findByRole("region", { name: "Enter the picks" });
    const asked = calls.filter((c) => c.url.endsWith("/from-draft"));
    expect(asked).toHaveLength(1);
    expect(JSON.parse(asked[0]?.body ?? "{}")).toEqual({ draftId: FEED, slot: 3 });
    expect(screen.getByTestId("pick-line").textContent).toContain("pick 78 of 150");
    expect(carried).toHaveBeenCalledOnce(); // the ask leaves the address
    expect(storage.data["ontheclock.practice.v1"]).toBe(NEW); // a reload finds it again
    expect(calls.some((c) => c.method === "POST" && !c.url.endsWith("/from-draft"))).toBe(false);
  });

  it("says why when the draft can't be carried over, and offers another try", async () => {
    const { fetch, calls } = server({ status: 404, body: { detail: "that draft is not open" } });
    const carried = open(memory(), fetch, `?from=${FEED}&slot=3`);
    await screen.findByText(/isn't following that draft any more/);
    expect(carried).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(calls.filter((c) => c.url.endsWith("/from-draft"))).toHaveLength(2));
  });

  it("does nothing without an ask", async () => {
    const { fetch, calls } = server({ status: 201, body: CARRIED });
    open(memory(), fetch, "");
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(calls.some((c) => c.url.endsWith("/from-draft"))).toBe(false);
  });
});
