/** This or that (#2711): the insertion, the list it makes and the page. Made-up players. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { BoardFetch } from "../src/board/load";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";
import { changes, merged, replay, startList, type Answer } from "../src/this-or-that/model";
import { keepProgress, PROGRESS_KEY, readProgress } from "../src/this-or-that/progress";
import { ThisOrThatApp } from "../src/this-or-that/ThisOrThatApp";

afterEach(cleanup);

/** The same numbers every run. */
function dice(seed: number): () => number {
  let state = seed;
  return () => {
    state = (state * 48271) % 2147483647;
    return state / 2147483647;
  };
}

const names = (n: number): string[] => Array.from({ length: n }, (_, i) => `p${i}`);
const ANSWERS: readonly Answer[] = ["keep", "up", "skip"];

/** Answers until there is nothing left to ask; every pair asked, in order. */
function play(start: readonly string[], answer: () => Answer) {
  const given: Answer[] = [];
  const asked: string[] = [];
  let state = replay(start, given);
  while (state.next !== null) {
    asked.push([state.next.upper, state.next.lower].sort().join(" "));
    given.push(answer());
    state = replay(start, given);
    expect(given.length).toBeLessThanOrEqual((start.length * (start.length - 1)) / 2);
  }
  return { list: state.list, given, asked };
}

describe("the insertion", () => {
  it("always ends with the same players, asking no pair twice", () => {
    const roll = dice(7);
    let answered = 0;
    for (let round = 0; round < 200; round += 1) {
      const start = names(2 + Math.floor(roll() * 11));
      const end = play(start, () => ANSWERS[Math.floor(roll() * 3)] as Answer);
      answered += end.given.length;
      expect([...end.list].sort()).toEqual([...start].sort());
      expect(new Set(end.asked).size).toBe(end.asked.length);
    }
    expect(answered).toBeGreaterThan(1000);
  });

  it("moves a winner up until he loses", () => {
    const start = ["a", "b", "c", "d"];
    expect(replay(start, ["keep", "keep", "up"]).list).toEqual(["a", "b", "d", "c"]);
    // d has passed c, and is asked about b next.
    expect(replay(start, ["keep", "keep", "up"]).next).toEqual({ upper: "b", lower: "d" });
    expect(replay(start, ["keep", "keep", "up", "up", "keep"]).list).toEqual(["a", "d", "b", "c"]);
  });

  it("sorts into the order of a person who knows what they want", () => {
    const want = ["c", "a", "d", "b"];
    const given: Answer[] = [];
    let state = replay(["a", "b", "c", "d"], given);
    while (state.next !== null) {
      const { upper, lower } = state.next;
      given.push(want.indexOf(upper) < want.indexOf(lower) ? "keep" : "up");
      state = replay(["a", "b", "c", "d"], given);
    }
    expect(state.list).toEqual(want);
  });

  it("is undone to the start one answer at a time", () => {
    const roll = dice(3);
    const start = names(8);
    const { given } = play(start, () => (roll() < 0.5 ? "up" : "keep"));
    expect(replay(start, given.slice(0, 0)).list).toEqual(start);
  });

  it("starts from the person's order, then ours, without the avoided", () => {
    const ranked = [3, 1, 2, 4].map((n) => ({
      playerId: `p${n}`,
      position: n === 4 ? "WR" : "RB",
      valueRank: n,
    }));
    expect(startList(ranked, [], new Set(), "RB", 24)).toEqual(["p1", "p2", "p3"]);
    expect(startList(ranked, ["p3"], new Set(["p2"]), null, 2)).toEqual(["p3", "p1"]);
  });

  it("keeps everybody else where they were", () => {
    // wr1 and wr2 are not asked about; rb3 is new to the list.
    const mine = ["wr1", "rb1", "wr2", "rb2"];
    const got = merged(mine, ["rb1", "rb2", "rb3"], ["rb3", "rb1", "rb2"]);
    expect(got).toEqual(["wr1", "rb3", "wr2", "rb1", "rb2"]);
    expect(changes(["a", "b", "c"], ["c", "a", "b"])).toEqual([
      { playerId: "c", from: 3, to: 1 },
      { playerId: "a", from: 1, to: 2 },
      { playerId: "b", from: 2, to: 3 },
    ]);
  });

  it("forgets progress that isn't progress", () => {
    const kept = new Map<string, string>();
    const storage = {
      getItem: (key: string) => kept.get(key) ?? null,
      setItem: (key: string, value: string) => void kept.set(key, value),
    };
    expect(readProgress(storage)).toBeNull();
    storage.setItem(PROGRESS_KEY, "{");
    expect(readProgress(storage)).toBeNull();
    storage.setItem(PROGRESS_KEY, '{"position":null,"start":[1],"answers":[]}');
    expect(readProgress(storage)).toBeNull();
    keepProgress(storage, { position: "RB", start: ["a"], answers: ["up"] });
    expect(readProgress(storage)?.answers).toEqual(["up"]);
  });
});

function player(n: number): BoardPlayer {
  return {
    playerId: `sleeper:${n}`,
    name: `Runner ${"ABCDEFGH"[n - 1]}`,
    position: "RB",
    team: "KC",
    points: 300 - n,
    value: 100 - n,
    valueRank: n,
    overallTier: 1,
    positionTier: 1,
    adp: n,
    adpGap: 0,
    label: null,
    adpChange: null,
    injury: null,
    bye: 9,
  };
}

const BOARD = {
  players: [1, 2, 3].map(player),
  historyDays: 0,
  teams: 12,
} as unknown as BoardOut;

/** The server: a board, notes and an order that are written to. */
function server(listed: readonly number[] = []) {
  const notes = new Map<string, NoteOut>(
    listed.map((n) => [
      `sleeper:${n}`,
      { playerId: `sleeper:${n}`, tag: "target", note: "", updatedAt: "2026-12-01T00:00:00Z" },
    ]),
  );
  let order: string[] = listed.map((n) => `sleeper:${n}`);
  const fetch: BoardFetch = async (url, init) => {
    await Promise.resolve();
    const path = new URL(url, "http://here").pathname;
    const ok = (body: unknown) => ({ status: 200, json: () => Promise.resolve(body) });
    const sent = init.body === undefined ? null : JSON.parse(init.body);
    if (path === "/api/v1/board/notes/order") {
      if (init.method === "PUT") order = sent.players;
      return ok({ players: order });
    }
    if (path === "/api/v1/board/notes") return ok([...notes.values()]);
    if (path.startsWith("/api/v1/board/notes/")) {
      const id = decodeURIComponent(path.slice("/api/v1/board/notes/".length));
      if (sent.tag === null && sent.note === "") notes.delete(id);
      else notes.set(id, { playerId: id, ...sent, updatedAt: "2026-12-02T00:00:00Z" });
      return ok(notes.get(id) ?? null);
    }
    if (path === "/api/v1/board") return ok(BOARD);
    if (path.endsWith("/seasons")) {
      return ok({ playerId: "1", seasons: [{ year: 2026, perGame: 14.25 }], missed: [] });
    }
    return { status: 404, json: () => Promise.resolve(null) };
  };
  return { fetch, notes, order: () => order };
}

function open(fetch: BoardFetch, kept = new Map<string, string>()) {
  kept.set("ontheclock.dashboard.v1", JSON.stringify({ token: "made-up" }));
  const storage = {
    getItem: (key: string) => kept.get(key) ?? null,
    setItem: (key: string, value: string) => void kept.set(key, value),
  };
  render(<ThisOrThatApp serverUrl="http://localhost" storage={storage} fetch={fetch} />);
  return kept;
}

const start = async (): Promise<void> => {
  const button = await screen.findByRole("button", { name: "Start" });
  await waitFor(() => expect(button).toHaveProperty("disabled", false));
  fireEvent.click(button);
  await screen.findByRole("heading", { name: "Which would you rather have?" });
};
const card = (letter: string) =>
  screen.getByRole("button", { name: new RegExp(`^.*Runner ${letter}(?!,)`) });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

describe("the page", () => {
  it("takes the keyboard on when a press takes its button away", async () => {
    open(server().fetch);
    await start();
    await waitFor(() => expect(document.activeElement?.textContent).toBe("This or that"));
    screen.getByRole("button", { name: "Finish here" }).focus();
    click("Finish here");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Your new order"));
    screen.getByRole("button", { name: "Start over" }).focus();
    click("Start over");
    await waitFor(() => expect(document.activeElement?.textContent).toBe("This or that"));
  });

  it("asks, shows the new order, saves it and undoes it", async () => {
    const at = server();
    open(at.fetch);
    await start();
    await screen.findAllByText("14.3 points a game in 2026");
    fireEvent.click(card("B")); // over A
    fireEvent.click(card("A")); // over C, asked next
    await screen.findByRole("heading", { name: "Your new order" });
    click("Save as my list");
    await screen.findByText(/Saved as your list/);
    await waitFor(() => expect(at.order()).toEqual(["sleeper:2", "sleeper:1", "sleeper:3"]), {
      timeout: 3000,
    });
    expect(at.notes.size).toBe(3);
    click("Undo");
    await screen.findByText(/Your list is as it was/);
    expect(at.notes.size).toBe(0);
  });

  it("says so before saving over a list", async () => {
    const at = server([3]);
    open(at.fetch);
    await start();
    click("Finish here");
    click("Save as my list");
    await screen.findByText(/You already have 1 on your list/);
    click("Keep it as it is");
    expect(at.notes.size).toBe(1);
  });

  it("comes back where it was left, and undoes an answer", async () => {
    const at = server();
    const kept = open(at.fetch);
    await start();
    click("Can't choose");
    cleanup();
    open(at.fetch, kept);
    // The round waits behind "Go on", first on the page.
    await screen.findByText("RB, top 3 · 1 answered");
    expect(document.querySelector(".ott-setup button")?.textContent).toBe("Go on");
    click("Go on");
    await screen.findByText("1 answered");
    click("Undo");
    await screen.findByText("0 answered");
    expect(screen.getByRole("button", { name: "Undo" })).toHaveProperty("disabled", true);
  });

  it("moves between the two cards with the arrow keys", async () => {
    open(server().fetch);
    await start();
    fireEvent.keyDown(window, { key: "ArrowRight" });
    expect(document.activeElement?.textContent).toContain("Runner B");
    fireEvent.keyDown(window, { key: "ArrowLeft" });
    expect(document.activeElement?.textContent).toContain("Runner A");
  });

  it.each([
    ["no league", {}],
    ["a Sleeper league", { "ontheclock.league.v1": '{"username":"made","leagueId":"1"}' }],
    ["an ESPN league", { "ontheclock.league.espn.v1": "424242" }],
  ])("asks for each player's picture and club logo with %s", async (_, entries) => {
    open(server().fetch, new Map(Object.entries(entries)));
    await start();
    const sources = [...document.querySelectorAll(".ott-card img")].map((i) =>
      i.getAttribute("src"),
    );
    expect(sources).toContain("https://sleepercdn.com/content/nfl/players/thumb/1.jpg");
    expect(sources).toContain("https://sleepercdn.com/content/nfl/players/thumb/2.jpg");
    expect(sources.filter((src) => src?.includes("/teamlogos/"))).toHaveLength(2);
    // The picture is part of the card: no second thing to press inside it.
    expect(document.querySelector(".ott-card button")).toBeNull();
  });

  it("fills the bar as the questions go down, and back only on Undo", async () => {
    open(server().fetch);
    await start();
    const at = () => Number(screen.getByRole("progressbar").getAttribute("aria-valuenow"));
    expect(at()).toBe(0);
    fireEvent.click(card("A")); // keeps A above B; B and C come next
    expect(at()).toBe(1);
    screen.getByText("Down to 2 of 3");
    click("Undo");
    expect(at()).toBe(0);
    fireEvent.click(card("A"));
    fireEvent.click(card("B"));
    await screen.findByRole("heading", { name: "Your new order" });
  });

  it("lists the new order as rows that open each player, and links to My list", async () => {
    open(server().fetch);
    await start();
    fireEvent.click(card("B"));
    click("Finish here");
    const rows = [...document.querySelectorAll(".ott-list li")];
    expect(rows.map((r) => r.querySelector(".ott-name")?.textContent)).toEqual([
      "Runner B",
      "Runner A",
      "Runner C",
    ]);
    expect(rows[0]?.textContent).toContain("up 1 from 2");
    for (const letter of "ABC") {
      screen.getByRole("button", { name: `Runner ${letter}, player details` });
    }
    click("Save as my list");
    const link = await screen.findByRole("link", { name: "See it on the Board" });
    expect(link.getAttribute("href")).toBe("/app/board/#my-list");
  });

  it("shows no average pick", async () => {
    open(server().fetch);
    await start();
    expect(document.body.textContent).not.toMatch(/ADP|average pick/i);
  });

  it("shows the Board's tiles under Details, still with no average pick", async () => {
    open(server().fetch);
    await start();
    // The Board's facts come a moment after the players do.
    await new Promise((done) => setTimeout(done, 100));
    fireEvent.click(screen.getAllByRole("button", { name: /Runner A, player details/ })[0]!);
    const view = await screen.findByRole("dialog");
    expect(view.textContent).toContain("Value rank");
    expect(view.textContent).not.toMatch(/Avg pick|Usually goes|average pick/i);
    expect(view.querySelector(".otl-mine, .otbp-to")).toBeNull();
  });
});
