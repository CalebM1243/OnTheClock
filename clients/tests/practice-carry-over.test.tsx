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
      const older = { ...CARRIED, draftId: OLD, teams: 12, picksMade: 3, entered: ["1", "2", "3"] };
      return Promise.resolve({
        status: 200,
        json: () => Promise.resolve(path.endsWith(OLD) ? older : CARRIED),
      });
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
    await screen.findByText(/aren't following that draft any more/);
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

describe("the ask is used once, and never mixes up another draft's settings", () => {
  const OLDCOPY = {
    draftId: OLD,
    settings: { mode: "byHand", teams: 12, slot: 7, rounds: 16 },
    entered: ["1", "2", "3"],
    complete: false,
  };

  it("does not send the ask again when a new access key is typed", async () => {
    const { fetch, calls } = server({ status: 201, body: CARRIED });
    let refuse = false;
    const flaky: PracticeFetch = (url, init) =>
      refuse && url.includes("/players")
        ? Promise.resolve({ status: 401, json: () => Promise.resolve({ detail: "no" }) })
        : fetch(url, init);
    open(memory(), flaky, `?from=${FEED}&slot=3`);
    await screen.findByRole("region", { name: "Enter the picks" });
    refuse = true;
    fireEvent.input(await screen.findByLabelText("Player picked"), { target: { value: "ch" } });
    const key = await waitFor(() => {
      const found = document.querySelector<HTMLInputElement>('input[type="password"]');
      if (found === null) throw new Error("no key box");
      return found;
    });
    refuse = false;
    fireEvent.input(key, { target: { value: "k".repeat(40) } });
    fireEvent.submit(key.closest("form") as HTMLFormElement);
    await new Promise((resolve) => setTimeout(resolve, 80));
    expect(calls.filter((c) => c.url.endsWith("/from-draft"))).toHaveLength(1);
  });

  it("keeps an older by-hand copy with its own settings after carrying over and a reload", async () => {
    const { fetch } = server({ status: 201, body: CARRIED });
    const storage = memory({
      "ontheclock.practice.v1": OLD,
      "ontheclock.practice.hand.v1": JSON.stringify(OLDCOPY),
    });
    open(storage, fetch, `?from=${FEED}&slot=3`);
    await screen.findByRole("region", { name: "Enter the picks" });
    expect(JSON.parse(storage.data["ontheclock.practice.hand.v1"] ?? "{}").draftId).toBe(OLD);
    cleanup();
    open(storage, fetch, "");
    await screen.findByRole("region", { name: "Enter the picks" });
    await new Promise((resolve) => setTimeout(resolve, 50));
    const kept = JSON.parse(storage.data["ontheclock.practice.hand.v1"] ?? "{}");
    expect(kept.draftId).toBe(OLD);
    expect(kept.settings.teams).toBe(12);
  });

  it("asks for the key, not the failure text, when the server wants one", async () => {
    const { fetch } = server({ status: 401, body: { detail: "no" } });
    open(memory(), fetch, `?from=${FEED}&slot=3`);
    await waitFor(() => expect(document.querySelector('input[type="password"]')).not.toBeNull());
    expect(screen.queryByText(/aren't following that draft/)).toBeNull();
    expect(screen.queryByText(/Carrying over/)).toBeNull();
    expect(screen.queryByText("no")).toBeNull(); // the server's words are not shown
    expect(screen.queryByRole("button", { name: "Try again" })).toBeNull();
  });

  it("drops only the picks on screen when New draft is pressed, not another draft's copy", async () => {
    const { fetch } = server({ status: 201, body: CARRIED });
    const storage = memory({
      "ontheclock.practice.v1": OLD,
      "ontheclock.practice.hand.v1": JSON.stringify(OLDCOPY),
    });
    open(storage, fetch, `?from=${FEED}&slot=3`);
    await screen.findByRole("region", { name: "Enter the picks" });
    fireEvent.click(screen.getByRole("button", { name: "New draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, drop them" }));
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(JSON.parse(storage.data["ontheclock.practice.hand.v1"] ?? "null").draftId).toBe(OLD);
  });

  it("waits for the lookup of the earlier draft before asking, so the carried board wins", async () => {
    const { fetch, calls } = server({ status: 201, body: CARRIED });
    let answerLookup: () => void = () => undefined;
    const slow: PracticeFetch = (url, init) =>
      new URL(url).pathname.endsWith(OLD)
        ? new Promise((resolve) => {
            answerLookup = () => resolve(fetch(url, init));
          })
        : fetch(url, init);
    const storage = memory({ "ontheclock.practice.v1": OLD });
    open(storage, slow, `?from=${FEED}&slot=3`);
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(calls.some((c) => c.url.endsWith("/from-draft"))).toBe(false);
    answerLookup();
    await screen.findByRole("region", { name: "Enter the picks" });
    await waitFor(() => expect(storage.data["ontheclock.practice.v1"]).toBe(NEW));
    expect(screen.getByTestId("pick-line").textContent).toContain("pick 78 of 150");
  });
});
