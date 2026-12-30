import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { pickLine } from "../src/practice/Hand";
import { loadHandCopy } from "../src/practice/hand-copy";
import { PracticeApp } from "../src/practice/PracticeApp";
import type { PracticeFetch, PracticePlayer, PracticeState } from "../src/practice/load";
import { loadSetup } from "../src/site/league-setup";
import { spotRadios, spotValue, tapSpot } from "./spot-buttons";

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

/** "Your league" with the draft spot known (by hand the spot is a fact about the room). */
const SPOT_ONE = JSON.stringify({ slot: 1 });

function memory(start: Record<string, string> = {}): TextStore & { data: Record<string, string> } {
  const data: Record<string, string> = { "ontheclock.setup.v1": SPOT_ONE, ...start };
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
    notes: [
      "Traded picks and keepers are not used here: if your league has any, the pick on the clock may belong to another team than shown.",
    ],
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
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByRole("region", { name: "Enter the picks" });
    const started = seen.find((s) => s.method === "POST");
    expect(JSON.parse(started?.body ?? "{}")).toMatchObject({
      mode: "byHand",
      slot: 1,
      draftType: "snake",
    });
  });

  it("starts in two taps with no spot saved: the spot, kept in Your league, then Start", async () => {
    const { fetch, seen } = room();
    const storage = memory({ "ontheclock.setup.v1": JSON.stringify({ slot: 0 }) });
    open(storage, fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    expect(screen.getByText("Tap your spot to see your picks.")).toBeTruthy();
    expect(screen.queryByText(/"Change" above/)).toBeNull();
    expect(screen.queryByText("Random spot")).toBeNull();
    const start = screen.getByRole("button", { name: "Choose your draft spot" });
    expect(start.getAttribute("data-waiting")).toBe("true");
    fireEvent.submit(start.closest("form")!);
    expect(seen.some((s) => s.method === "POST")).toBe(false);
    // The press goes to the buttons, and chooses none of them.
    expect(document.activeElement).toBe(spotRadios()[0]);
    expect(spotValue()).toBeUndefined();
    tapSpot(4);
    await waitFor(() => expect(loadSetup(storage).slot).toBe(4));
    expect(spotValue()).toBe("4");
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByRole("region", { name: "Enter the picks" });
    const started = seen.find((s) => s.method === "POST");
    expect(JSON.parse(started?.body ?? "{}")).toMatchObject({ mode: "byHand", slot: 4 });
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
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "9509", pickNo: 1 });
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
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "4866", pickNo: 1 });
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
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "4866", pickNo: 1 });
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

  it("offers to start again when the server loses the draft while a name is being looked up", async () => {
    const settings = { teams: 12, slot: 7, mode: "byHand" as const, draftType: "snake" as const };
    const storage = memory({
      "ontheclock.practice.v1": DRAFT,
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings, entered: ["9509"] }),
    });
    const base = room({ started: AFTER_ONE });
    const fetch: PracticeFetch = (url, init) =>
      url.includes("/players") && url.includes("q=ch")
        ? Promise.resolve({ status: 404, json: () => Promise.resolve({ detail: "gone" }) })
        : base.fetch(url, init);
    open(storage, fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    await screen.findByRole("button", { name: "Start again from your 1 pick" });
  });

  it("tries a failed lookup again by itself", async () => {
    const base = room({ started: AFTER_ONE });
    let failures = 1;
    const fetch: PracticeFetch = (url, init) => {
      if (url.includes("/players") && url.includes("q=ch") && failures-- > 0) {
        return Promise.resolve({ status: 503, json: () => Promise.resolve({ detail: "down" }) });
      }
      return base.fetch(url, init);
    };
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    await screen.findByText("Ja'Marr Chase (WR, CIN)", {}, { timeout: 4000 });
  });

  it("does not send a refused lookup again by itself", async () => {
    const base = room({ started: AFTER_ONE });
    let asked = 0;
    const fetch: PracticeFetch = (url, init) => {
      if (url.includes("/players") && url.includes("q=ch")) {
        asked += 1;
        return Promise.resolve({ status: 401, json: () => Promise.resolve({ detail: "no key" }) });
      }
      return base.fetch(url, init);
    };
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    await waitFor(() => expect(asked).toBe(1));
    await new Promise((r) => setTimeout(r, 2600));
    expect(asked).toBe(1);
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

  it("keeps the copy when a practice draft is started, and offers it again", async () => {
    const copy = JSON.stringify({ draftId: DRAFT, settings: { teams: 12 }, entered: ["1"] });
    const storage = memory({ [HAND_KEY]: copy });
    const { fetch } = room({ started: state({ byHand: false }) });
    open(storage, fetch);
    await screen.findByRole("button", { name: "Start again from your 1 pick" });
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByRole("region", { name: "Practice draft" });
    expect(storage.data[HAND_KEY]).toBe(copy);
  });

  it("asks before dropping leftover picks, naming how many", async () => {
    const storage = memory({
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings: {}, entered: ["1", "2", "3"] }),
    });
    open(storage, room().fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Drop these picks" }));
    await screen.findByText("Drop your 3 picks for good?");
    fireEvent.click(screen.getByRole("button", { name: "Keep them" }));
    expect(storage.data[HAND_KEY]).not.toBe("");
    fireEvent.click(screen.getByRole("button", { name: "Drop these picks" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, drop them" }));
    await waitFor(() => expect(storage.data[HAND_KEY]).toBe(""));
    expect(screen.queryByRole("button", { name: /Start again/ })).toBeNull();
  });

  it("offers the picks again when a pick finds the draft gone (a server restart)", async () => {
    const storage = memory({
      "ontheclock.practice.v1": DRAFT,
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings: { teams: 12 }, entered: [] }),
    });
    const base = room({ started: AFTER_ONE });
    let gone = false;
    const fetch: PracticeFetch = (url, init) =>
      gone && url.endsWith("/pick")
        ? Promise.resolve({ status: 404, json: () => Promise.resolve({ detail: "gone" }) })
        : base.fetch(url, init);
    open(storage, fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    await waitFor(() => expect(loadHandCopy(storage)?.entered).toEqual(["9509"]));
    gone = true;
    fireEvent.input(box, { target: { value: "sa" } });
    await screen.findByText("Saquon Barkley (RB, PHI)");
    fireEvent.submit(box.closest("form")!);
    await screen.findByRole("button", { name: "Start again from your 1 pick" });
    expect(loadHandCopy(storage)?.entered).toEqual(["9509"]); // kept
  });

  it("asks before New draft drops picks, and ends the draft on the server", async () => {
    const storage = memory({ "ontheclock.practice.v1": DRAFT });
    const { fetch, seen } = room({ started: AFTER_ONE });
    open(storage, fetch);
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    await screen.findByText("End this draft and drop its 1 pick?");
    fireEvent.click(screen.getByRole("button", { name: "Keep the draft" }));
    expect(seen.some((x) => x.method === "DELETE")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "New draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, drop them" }));
    await screen.findByRole("button", { name: "Start the practice draft" });
    expect(seen.some((x) => x.method === "DELETE")).toBe(true);
    expect(storage.data[HAND_KEY]).toBe("");
  });

  it("says it is the server, not a lost draft, for a 503, and offers a retry", async () => {
    const copy = JSON.stringify({ draftId: DRAFT, settings: {}, entered: ["9509"] });
    const storage = memory({ "ontheclock.practice.v1": DRAFT, [HAND_KEY]: copy });
    let up = false;
    const fetch: PracticeFetch = (url, init) =>
      up
        ? room({ started: AFTER_ONE }).fetch(url, init)
        : Promise.resolve({ status: 503, json: () => Promise.resolve({ detail: "busy now" }) });
    open(storage, fetch);
    await screen.findByText("busy now");
    // Not the "start again" offer for a draft the server may still have.
    expect(screen.queryByRole("button", { name: /Start again/ })).toBeNull();
    up = true;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("region", { name: "Enter the picks" });
  });

  it("sends the pick number it believes is next and shows the board as it is after a refusal", async () => {
    const base = room({ started: AFTER_ONE });
    let pickBody = "";
    const fetch: PracticeFetch = (url, init) => {
      if (url.endsWith("/pick")) {
        pickBody = init.body ?? "";
        return Promise.resolve({
          status: 409,
          json: () => Promise.resolve({ detail: "the board has moved on" }),
        });
      }
      return base.fetch(url, init);
    };
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "sa" } });
    await screen.findByText("Saquon Barkley (RB, PHI)");
    fireEvent.submit(box.closest("form")!);
    await screen.findByText("the board has moved on");
    expect(JSON.parse(pickBody)).toEqual({ playerId: "4866", pickNo: 2 });
    // What was typed is back for another try, and the board was loaded again.
    expect(box.value).toBe("sa");
    expect(
      base.seen.filter((x) => x.method === "GET" && !/\/players|\/nfl\/byes/.test(x.url)).length,
    ).toBe(2);
  });

  it("leaves the box empty when the answer was lost but the reloaded board has the pick", async () => {
    const before = room();
    const after = room({ started: AFTER_ONE });
    let lost = false;
    const fetch: PracticeFetch = (url, init) => {
      if (url.endsWith("/pick")) {
        lost = true;
        return Promise.resolve({
          status: 503,
          json: () => Promise.resolve({ detail: "try again" }),
        });
      }
      return (lost ? after : before).fetch(url, init);
    };
    open(memory({ "ontheclock.practice.v1": DRAFT }), fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "sa" } });
    await screen.findByText("Saquon Barkley (RB, PHI)");
    fireEvent.submit(box.closest("form")!);
    await screen.findByText("try again");
    // The board shows the server already has the pick, so the old name is not given back.
    expect(box.value).toBe("");
  });

  it("empties the box when a pick is sent so the next name starts clean", async () => {
    const { fetch } = room();
    open(memory(), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    await screen.findByText("Ja'Marr Chase (WR, CIN)");
    fireEvent.submit(box.closest("form")!);
    expect(box.value).toBe(""); // at once, not when the answer comes
    fireEvent.input(box, { target: { value: "bij" } });
    // The answer arrives (the board moves to pick 2): the letters typed meanwhile stay.
    await waitFor(() => expect(screen.getByTestId("pick-line").textContent).toContain("1.02"));
    expect(box.value).toBe("bij");
  });

  it("does not take the first match of longer text when Enter was pressed on shorter", async () => {
    const pending: (() => void)[] = [];
    const base = room();
    const slow: PracticeFetch = (url, init) => {
      if (url.includes("/players") && url.includes("q=ch")) {
        return new Promise((resolve) => {
          pending.push(() => void base.fetch(url, init).then(resolve));
        });
      }
      return base.fetch(url, init);
    };
    open(memory(), slow);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    fireEvent.submit(box.closest("form")!);
    fireEvent.input(box, { target: { value: "cha" } }); // typing on cancels the Enter
    pending.forEach((release) => release());
    await screen.findByText("Ja'Marr Chase (WR, CIN)");
    await new Promise((r) => setTimeout(r, 50));
    expect(base.seen.some((x) => x.url.endsWith("/pick"))).toBe(false);
  });

  it("enters someone who isn't on the list", async () => {
    const { fetch, seen } = room();
    open(memory(), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Someone not on this list" }));
    await waitFor(() => expect(seen.some((x) => x.url.endsWith("/pick"))).toBe(true));
    const sent = seen.find((x) => x.url.endsWith("/pick"));
    expect(JSON.parse(sent?.body ?? "{}")).toEqual({ playerId: "unlisted", pickNo: 1 });
  });

  it("shows the draft's notes (traded picks and keepers) on the page", async () => {
    open(memory({ "ontheclock.practice.v1": DRAFT }), room().fetch);
    await screen.findByText(/Traded picks and keepers are not used here/);
  });

  it("asks before a new by-hand draft replaces kept picks", async () => {
    const copy = JSON.stringify({ draftId: DRAFT, settings: {}, entered: ["9509", "4866"] });
    const { fetch, seen } = room();
    open(memory({ [HAND_KEY]: copy }), fetch);
    fireEvent.click(await screen.findByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    await screen.findByText(/Your 2 kept picks of an unfinished draft will be dropped/);
    expect(seen.some((x) => x.method === "POST")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Keep them" }));
    expect(screen.queryByText(/will be dropped/)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, start a new draft" }));
    await screen.findByRole("region", { name: "Enter the picks" });
    expect(seen.filter((x) => x.method === "POST")).toHaveLength(1);
  });

  it("ends the old draft on the server once it was started again", async () => {
    const other = `practice-${"ef56".repeat(8)}`;
    const copy = JSON.stringify({ draftId: DRAFT, settings: {}, entered: ["9509"] });
    const { fetch, seen } = room({ started: state({ draftId: other }) });
    open(memory({ [HAND_KEY]: copy }), fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Start again from your 1 pick" }));
    await screen.findByRole("region", { name: "Enter the picks" });
    await waitFor(() =>
      expect(seen.some((x) => x.method === "DELETE" && x.url.endsWith(DRAFT))).toBe(true),
    );
  });
});

describe("when the server is switched off", () => {
  const HOST_404 = JSON.stringify({ status: "error", code: 404, message: "Application not found" });
  const host = (): Promise<Response> => Promise.resolve(new Response(HOST_404, { status: 404 }));

  it("keeps a by-hand board while a name is looked up, and goes on when the server is back", async () => {
    const settings = { teams: 12, slot: 7, mode: "byHand" as const, draftType: "snake" as const };
    const storage = memory({
      "ontheclock.practice.v1": DRAFT,
      [HAND_KEY]: JSON.stringify({ draftId: DRAFT, settings, entered: ["9509"] }),
    });
    const base = room({ started: AFTER_ONE });
    let off = true;
    const fetch: PracticeFetch = (url, init) =>
      off && url.includes("/players") && url.includes("q=ch") ? host() : base.fetch(url, init);
    open(storage, fetch);
    const box = await screen.findByLabelText<HTMLInputElement>("Player picked");
    fireEvent.input(box, { target: { value: "ch" } });
    await screen.findByText(/switched off or restarting/);
    // The board stays, nothing offers to start again, and the picks are still kept.
    expect(screen.queryByRole("button", { name: /Start again/ })).toBeNull();
    expect(screen.getByLabelText("Player picked")).toBeTruthy();
    expect(storage.data[HAND_KEY]).toContain("9509");
    off = false;
    await screen.findByText("Ja'Marr Chase (WR, CIN)", {}, { timeout: 4000 });
  });

  it("keeps a remembered practice draft when the page is opened while the server is off", async () => {
    const storage = memory({ "ontheclock.practice.v1": DRAFT });
    const base = room({ started: state({ byHand: false }) });
    let off = true;
    const fetch: PracticeFetch = (url, init) =>
      off && init.method === "GET" ? host() : base.fetch(url, init);
    open(storage, fetch);
    await screen.findByText(/switched off or restarting/);
    expect(storage.data["ontheclock.practice.v1"]).toBe(DRAFT);
    off = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await screen.findByRole("region", { name: "Practice draft" });
  });
});
