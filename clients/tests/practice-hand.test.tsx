import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { pickLine } from "../src/practice/Hand";
import { loadHandCopy } from "../src/practice/hand-copy";
import { PracticeApp } from "../src/practice/PracticeApp";
import type { PracticeFetch, PracticePlayer, PracticeState } from "../src/practice/load";

afterEach(cleanup);

const BASE = "https://otc.example";
const DRAFT = `practice-${"cd34".repeat(8)}`;
const HAND_KEY = "ontheclock.practice.hand.v1";

const CHASE: PracticePlayer = {
  playerId: "9509",
  name: "Ja'Marr Chase",
  position: "WR",
  nflTeam: "CIN",
  adp: 2.1,
};
const BARKLEY: PracticePlayer = {
  playerId: "4866",
  name: "Saquon Barkley",
  position: "RB",
  nflTeam: "PHI",
  adp: 3.4,
};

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

function state(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: DRAFT,
    slot: 7,
    managerId: "m7",
    teams: 12,
    rounds: 15,
    picksMade: 0,
    totalPicks: 180,
    complete: false,
    yourTurn: false,
    clock: { pickNo: 1, round: 1, roundPick: 1, slot: 1, managerId: "m1" },
    clockTeam: "Team 1",
    recent: [],
    mine: [],
    leaguemates: [],
    notes: [],
    auction: null,
    byHand: true,
    entered: [],
    canUndo: false,
    ...extra,
  };
}

const AFTER_ONE = state({
  picksMade: 1,
  clock: { pickNo: 2, round: 1, roundPick: 2, slot: 2, managerId: "m2" },
  clockTeam: "Team 2",
  recent: [
    { pickNo: 1, round: 1, team: "Team 1", isYou: false, name: "Ja'Marr Chase", position: "WR" },
  ] as unknown as PracticeState["recent"],
  entered: ["9509"],
  canUndo: true,
});

type Seen = { url: string; method: string; body?: string };

/** A server that matches players by a typed name and keeps what it was asked. */
function room(
  options: { started?: PracticeState; players?: PracticePlayer[]; resumeStatus?: number } = {},
): { fetch: PracticeFetch; seen: Seen[] } {
  const seen: Seen[] = [];
  const everyone = options.players ?? [CHASE, BARKLEY];
  const fetch: PracticeFetch = (url, init) => {
    const one: Seen = { url, method: init.method ?? "GET" };
    if (init.body !== undefined) one.body = init.body;
    seen.push(one);
    const answer = ((): { status: number; body: unknown } => {
      if (url.includes("/players")) {
        const q = (new URL(url).searchParams.get("q") ?? "").toLowerCase();
        const found = everyone.filter((p) => p.name.toLowerCase().includes(q));
        return { status: 200, body: { players: found } };
      }
      if (url.endsWith("/pick")) return { status: 200, body: AFTER_ONE };
      if (url.endsWith("/undo")) return { status: 200, body: options.started ?? state() };
      if (init.method === "POST") return { status: 201, body: options.started ?? state() };
      return options.resumeStatus === undefined
        ? { status: 200, body: options.started ?? state() }
        : { status: options.resumeStatus, body: { detail: "gone" } };
    })();
    return Promise.resolve({ status: answer.status, json: () => Promise.resolve(answer.body) });
  };
  return { fetch, seen };
}

const noChannel = (): { start(): void; stop(): void; retry(): void } => ({
  start: () => undefined,
  stop: () => undefined,
  retry: () => undefined,
});

function open(storage: TextStore, fetch: PracticeFetch): void {
  render(<PracticeApp serverUrl={BASE} storage={storage} fetch={fetch} createClient={noChannel} />);
}

describe("entering picks by hand", () => {
  it("says whose pick it is as round.pick and the team", () => {
    expect(
      pickLine(
        state({ clock: { ...state().clock!, round: 4, roundPick: 7 }, clockTeam: "Team 6" }),
      ),
    ).toBe("4.07, Team 6");
    expect(pickLine(state({ yourTurn: true }))).toBe("1.01, your pick");
    expect(pickLine(state({ clock: null }))).toBe("");
  });

  it("starts a by-hand draft with the person's own draft spot and no auction", async () => {
    const { fetch, seen } = room();
    open(memory(), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    expect(screen.queryByText("Draft type")).toBeNull();
    expect(screen.queryByRole("option", { name: "Random" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByRole("region", { name: "Enter the picks" });
    const started = seen.find((s) => s.method === "POST");
    expect(JSON.parse(started?.body ?? "{}")).toMatchObject({
      mode: "byHand",
      slot: 1,
      draftType: "snake",
    });
  });

  it("shows who Enter takes, takes the first match with only typing and Enter, and is ready again", async () => {
    const { fetch, seen } = room();
    const storage = memory();
    open(storage, fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    expect(screen.getByTestId("pick-line").textContent).toContain("1.01, Team 1");
    fireEvent.input(box, { target: { value: "ch" } });
    await screen.findByText("Ja'Marr Chase (WR, CIN)");
    fireEvent.submit(box.closest("form")!);
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/pick"))).toBe(true));
    const sent = seen.find((s) => s.url.endsWith("/pick"));
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "9509" });
    // The box is empty and focused for the next pick, and the line moved on.
    await waitFor(() =>
      expect(screen.getByTestId("pick-line").textContent).toContain("1.02, Team 2"),
    );
    await waitFor(() => expect(box.value).toBe(""));
    expect(document.activeElement).toBe(box);
    // The browser keeps the picks.
    await waitFor(() => expect(loadHandCopy(storage)?.entered).toEqual(["9509"]));
  });

  it("waits for the matches of what was typed rather than taking an older first match", async () => {
    const pending: (() => void)[] = [];
    const base = room();
    const slow: PracticeFetch = (url, init) => {
      if (url.includes("/players") && url.includes("q=sa")) {
        return new Promise((resolve) => {
          pending.push(() => {
            void base.fetch(url, init).then(resolve);
          });
        });
      }
      return base.fetch(url, init);
    };
    open(memory(), slow);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    await screen.findByText("Ja'Marr Chase", { selector: "span.otp-name" });
    fireEvent.input(box, { target: { value: "sa" } });
    fireEvent.submit(box.closest("form")!); // Enter before "sa" was answered
    expect(base.seen.some((s) => s.url.endsWith("/pick"))).toBe(false);
    pending.forEach((release) => release());
    await waitFor(() => expect(base.seen.some((s) => s.url.endsWith("/pick"))).toBe(true));
    const sent = base.seen.find((s) => s.url.endsWith("/pick"));
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "4866" });
  });

  it("asks for a name first and says when nobody matches, sending nothing", async () => {
    const { fetch, seen } = room();
    open(memory(), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.submit(box.closest("form")!);
    await screen.findByText("Type part of a name first.");
    fireEvent.input(box, { target: { value: "zzz" } });
    await screen.findByText("Nobody left matches.");
    fireEvent.submit(box.closest("form")!);
    await screen.findByText(/Nobody left matches that/);
    expect(seen.some((s) => s.url.endsWith("/pick"))).toBe(false);
  });

  it("takes a player by touch from the list", async () => {
    const { fetch, seen } = room();
    open(memory(), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Take Saquon Barkley" }));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/pick"))).toBe(true));
    const sent = seen.find((s) => s.url.endsWith("/pick"));
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "4866" });
  });

  it("undoes the last pick with one press and names it", async () => {
    const { fetch, seen } = room({ started: AFTER_ONE });
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const undo = await screen.findByRole("button", { name: "Undo Ja'Marr Chase" });
    expect((undo as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(undo);
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/undo"))).toBe(true));
    expect(seen.find((s) => s.url.endsWith("/undo"))?.method).toBe("POST");
  });

  it("can't undo before any pick", async () => {
    const { fetch } = room();
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const undo = await screen.findByRole("button", { name: "Undo last pick" });
    expect((undo as HTMLButtonElement).disabled).toBe(true);
  });

  it("offers to start again from the browser's picks when the server lost the draft", async () => {
    const settings = { teams: 12, slot: 7, mode: "byHand" as const, draftType: "snake" as const };
    const storage = memory({
      "ontheclock.practice.v1": DRAFT,
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings, entered: ["9509", "4866"] }),
    });
    const { fetch, seen } = room({ resumeStatus: 404, started: AFTER_ONE });
    open(storage, fetch);
    const again = await screen.findByRole("button", { name: "Start again from your 2 picks" });
    expect(storage.data["ontheclock.practice.v1"]).toBe(DRAFT); // not forgotten
    fireEvent.click(again);
    await screen.findByRole("region", { name: "Enter the picks" });
    const sent = seen.filter((s) => s.method === "POST")[0];
    expect(JSON.parse(sent?.body ?? "{}")).toMatchObject({
      mode: "byHand",
      slot: 7,
      picks: ["9509", "4866"],
    });
    expect(seen.filter((s) => s.method === "POST")).toHaveLength(1); // all picks in one request
  });

  it("says why starting again failed and keeps the offer", async () => {
    const settings = { teams: 12, slot: 7, mode: "byHand" as const };
    const storage = memory({
      "ontheclock.practice.v1": DRAFT,
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings, entered: ["9509"] }),
    });
    const fetch: PracticeFetch = (_url, init) =>
      Promise.resolve({
        status: init.method === "POST" ? 409 : 404,
        json: () => Promise.resolve({ detail: "pick 1: that player is not on the list" }),
      });
    open(storage, fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Start again from your 1 pick" }));
    await screen.findByText("pick 1: that player is not on the list");
    expect(screen.getByRole("button", { name: "Start again from your 1 pick" })).toBeTruthy();
  });

  it("ignores a damaged or foreign copy", () => {
    expect(loadHandCopy(memory())).toBeNull();
    for (const bad of [
      "not json",
      "[]",
      JSON.stringify({ draftId: "../x", settings: {}, entered: [] }),
      JSON.stringify({ draftId: DRAFT, settings: {}, entered: [1] }),
      JSON.stringify({ draftId: DRAFT, settings: null, entered: [] }),
      JSON.stringify({ draftId: DRAFT, settings: {}, entered: ["x".repeat(41)] }),
    ]) {
      expect(loadHandCopy(memory({ [HAND_KEY]: bad }))).toBeNull();
    }
  });

  it("drops the copy when a practice draft replaces it", async () => {
    const storage = memory({
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings: { teams: 12 }, entered: ["1"] }),
    });
    const { fetch } = room({ started: state({ byHand: false }) });
    open(storage, fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Start the practice draft" }));
    await screen.findByRole("region", { name: "Practice draft" });
    expect(storage.data[HAND_KEY]).toBe("");
  });
});
