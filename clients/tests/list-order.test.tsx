import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { moved } from "../src/board/MyListGroup";
import { dropAt } from "../src/ui/drop-at";
import { notesFileText, orderToLoad, parseNotesFile } from "../src/board/notes-file";
import type { BoardFetch } from "../src/board/load";
import type { BoardOut, BoardPlayer, NoteOut } from "../src/core/api.gen";
import { fetchPlacedTags, inOrder, placed, readOrder } from "../src/core/list-order";
import { mostAtRisk, myList } from "../src/core/my-list";
import { tagsById, type PlayerTag, type TagsFetch } from "../src/core/tags";
import type { OddsRow } from "../src/core/view";

class Memory {
  data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

beforeAll(() => {
  globalThis.matchMedia ??= (() => ({ matches: false })) as unknown as typeof matchMedia;
});
afterEach(cleanup);

const tag = (n: number, kind: PlayerTag["tag"] = "target"): PlayerTag => ({
  playerId: `sleeper:${n}`,
  tag: kind,
  note: "",
});
const row = (n: number, next: number): OddsRow =>
  ({ playerId: `${n}`, name: `Player ${n}`, next, following: next }) as unknown as OddsRow;

describe("the order", () => {
  it("puts the named first, in its order, and leaves the rest as they came", () => {
    const ids = ["sleeper:1", "sleeper:2", "sleeper:3", "sleeper:4"];
    expect(inOrder(ids, ["3", "sleeper:2", "sleeper:9"], (id) => id)).toEqual([
      "sleeper:3",
      "sleeper:2",
      "sleeper:1",
      "sleeper:4",
    ]);
    expect(inOrder(ids, [], (id) => id)).toEqual(ids);
  });

  it("moves a player to where another stood, either way", () => {
    expect(moved(["a", "b", "c", "d"], "c", "a")).toEqual(["c", "a", "b", "d"]);
    expect(moved(["a", "b", "c", "d"], "a", "c")).toEqual(["b", "c", "a", "d"]);
  });

  it("drops a dragged row after the rows that start above the finger", () => {
    expect(dropAt([10, 30, 50], 5)).toBe(0);
    expect(dropAt([10, 30, 50], 40)).toBe(2);
    expect(dropAt([10, 30, 50], 90)).toBe(3);
  });

  it("reads only a well-formed answer", () => {
    expect(readOrder({ players: ["sleeper:1"] })).toEqual(["sleeper:1"]);
    for (const bad of [null, [], {}, { players: [1] }]) expect(readOrder(bad)).toBeNull();
  });

  const rows = [row(1, 0.9), row(2, 0.1), row(3, 0.5)];

  it("is the draft's My list order, and never changes who is at risk first", () => {
    const tags = [tag(1), tag(2), tag(3)];
    const plain = myList(tagsById(tags), rows, []);
    const mine = myList(tagsById(placed(tags, ["sleeper:3", "sleeper:1"])), rows, []);
    expect(plain.here.map((r) => r.playerId)).toEqual(["1", "2", "3"]);
    expect(mine.here.map((r) => r.playerId)).toEqual(["3", "1", "2"]);
    expect(mostAtRisk(mine.here, true, 3)).toEqual(mostAtRisk(plain.here, true, 3));
    expect(rows.map((r) => r.playerId)).toEqual(["1", "2", "3"]);
  });

  it("is left out when it can't be read, and the tags still come", async () => {
    const asked: string[] = [];
    const fetch: TagsFetch = (url) => {
      asked.push(url);
      const order = url.endsWith("/order");
      return Promise.resolve({
        status: order ? 500 : 200,
        json: () => Promise.resolve([tag(1)]),
      });
    };
    expect(await fetchPlacedTags(fetch, "https://x.example", "k")).toEqual([tag(1)]);
    expect(asked.sort()).toEqual([
      "https://x.example/api/v1/board/notes",
      "https://x.example/api/v1/board/notes/order",
    ]);
  });
});

describe("the order in a notes file", () => {
  const note: NoteOut = {
    playerId: "sleeper:1",
    tag: "target",
    note: "",
    updatedAt: "2026-12-01T00:00:00Z",
  };
  const at = new Date("2026-12-27T00:00:00Z");

  it("goes out and comes back, and a file without one still loads", () => {
    const text = notesFileText([note], () => undefined, at, ["sleeper:1", "sleeper:2"]);
    const read = parseNotesFile(text);
    expect(read.kind === "ok" && read.order).toEqual(["sleeper:1", "sleeper:2"]);
    const old = parseNotesFile(notesFileText([note], () => undefined, at));
    expect(old.kind === "ok" && old.order).toBeUndefined();
  });

  it.each([["x"], ["sleeper:1", "sleeper:1"], "sleeper:1", [1]])(
    "refuses a damaged one: %j",
    (...order) => {
      const bad = order.length === 1 && order[0] === "sleeper:1" ? "sleeper:1" : order;
      const file = JSON.parse(notesFileText([note], () => undefined, at)) as object;
      expect(parseNotesFile(JSON.stringify({ ...file, order: bad })).kind).toBe("bad");
    },
  );

  it("replaces the order here, keeping those placed only here after", () => {
    expect(orderToLoad(["a", "b", "c"], ["c", "a"])).toEqual(["c", "a", "b"]);
    expect(orderToLoad(["a", "b"], ["a", "b"])).toBeNull();
    expect(orderToLoad(["a"], [])).toBeNull();
  });
});

const player = (n: number): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 100,
  value: 100 - n,
  valueRank: n,
  overallTier: 1,
  positionTier: 1,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});
const BOARD: BoardOut = {
  season: "2027",
  standsInFor: null,
  picksFrom: "sleeper",
  unread: false,
  source: "madeup",
  teams: 12,
  ppr: 1,
  passTd: 4,
  superflex: false,
  listField: "adp_ppr",
  adpSeason: null,
  researchUsed: false,
  adpDays: 7,
  historyDays: 8,
  replacement: {},
  players: [1, 2, 3, 4].map(player),
};

/** A server holding three listed players and an avoided one, in no order yet. */
function server(start: string[] = []) {
  const state = { order: start, puts: [] as string[][], fail: false, unread: false };
  const notes = [1, 2, 3, 4].map((n) => ({
    playerId: `sleeper:${n}`,
    tag: n === 4 ? "avoid" : "target",
    note: "",
    updatedAt: "2026-12-01T00:00:00Z",
  }));
  const fetch: BoardFetch = (url, init) => {
    const json = (body: unknown, status = 200) =>
      Promise.resolve({ status, json: () => Promise.resolve(body) });
    if (url.endsWith("/notes/order")) {
      if (init.method !== "PUT")
        return state.unread ? json(null, 500) : json({ players: state.order });
      const { players } = JSON.parse(init.body ?? "{}") as { players: string[] };
      state.puts.push(players);
      if (state.fail) return json(null, 500);
      state.order = players;
      return json({ players });
    }
    if (url.includes("/notes/")) {
      const body = JSON.parse(init.body ?? "{}") as { tag: string | null; note: string };
      const playerId = decodeURIComponent(url.split("/").at(-1) ?? "");
      if (body.tag === null && body.note === "") return json(null);
      return json({ ...body, playerId, updatedAt: "2026-12-02T00:00:00Z" });
    }
    if (url.endsWith("/notes")) return json(notes);
    return json(BOARD);
  };
  return { state, fetch };
}

describe("My list on My notes", () => {
  const names = (): string[] =>
    [...document.querySelectorAll(".otb-mylist .otb-name")].map((e) => e.textContent ?? "");
  const button = (which: "up" | "down", n: number): HTMLElement =>
    screen.getByRole("button", { name: `Move ${which}: Player ${n}` });
  const open = async (fetch: BoardFetch): Promise<void> => {
    render(<BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={fetch} />);
    await screen.findByText(/4 players in \d+ tiers?/, {}, { timeout: 3000 });
    fireEvent.click(screen.getByRole("button", { name: "My notes" }));
    await screen.findByText("My list", { exact: false, selector: "h3" });
  };
  const saved = (puts: string[][], count: number): Promise<void> =>
    waitFor(() => expect(puts).toHaveLength(count), { timeout: 3000 });
  const ids = (...n: number[]): string[] => n.map((i) => `sleeper:${i}`);

  it("lists the three list tags by value, with their badges, apart from Avoid", async () => {
    await open(server().fetch);
    expect(names()).toEqual(["Player 1", "Player 2", "Player 3"]);
    expect(document.querySelectorAll(".otb-mylist .otb-tag-target")).toHaveLength(3);
    expect(screen.getByText("Avoid", { selector: "h3", exact: false })).toBeTruthy();
  });

  it("numbers a row by its place on the list, and says our rank beside it", async () => {
    await open(server(ids(3)).fetch);
    await waitFor(() => expect(names()).toEqual(["Player 3", "Player 1", "Player 2"]));
    const all = (of: string): string[] =>
      [...document.querySelectorAll(`.otb-mylist ${of}`)].map((e) => e.textContent ?? "");
    expect(all(".otb-rank")).toEqual(["1", "2", "3"]);
    expect(all(".otb-ours")).toEqual(["our 3rd", "our 1st", "our 2nd"]);
    fireEvent.click(button("up", 2));
    expect(all(".otb-rank")).toEqual(["1", "2", "3"]);
    expect(all(".otb-ours")).toEqual(["our 3rd", "our 2nd", "our 1st"]);
  });

  it("brings the list into sight when the address asks for it", async () => {
    const seen = vi.fn();
    Element.prototype.scrollIntoView = seen;
    history.replaceState(null, "", "#my-list");
    render(
      <BoardApp serverUrl="https://otc.example" storage={new Memory()} fetch={server().fetch} />,
    );
    await screen.findByText("My list", { exact: false, selector: "h3" });
    expect(seen).toHaveBeenCalled();
  });

  it("moves with the buttons, keeps the focus, and saves once after the last move", async () => {
    const { state, fetch } = server();
    await open(fetch);
    await screen.findByRole("button", { name: "Move up: Player 3" });
    const up = button("up", 3);
    up.focus();
    fireEvent.click(up);
    expect(names()).toEqual(["Player 1", "Player 3", "Player 2"]);
    expect(document.activeElement).toBe(button("up", 3));
    fireEvent.click(button("up", 3));
    expect(names()).toEqual(["Player 3", "Player 1", "Player 2"]);
    expect(screen.getByText("Player 3 is now 1 of 3.")).toBeTruthy();
    // At the top: the button says so, and pressing it does nothing.
    expect(button("up", 3).getAttribute("aria-disabled")).toBe("true");
    fireEvent.click(button("up", 3));
    await saved(state.puts, 1);
    expect(state.puts).toEqual([ids(3, 1, 2)]);
  });

  it("opens in the saved order, with the unplaced after", async () => {
    await open(server(ids(3)).fetch);
    await waitFor(() => expect(names()).toEqual(["Player 3", "Player 1", "Player 2"]));
  });

  it("says a failed save, keeps the order shown, and saves on another try", async () => {
    const { state, fetch } = server();
    state.fail = true;
    await open(fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Move down: Player 1" }));
    await screen.findByText(/Your order wasn't saved/, {}, { timeout: 3000 });
    expect(names()).toEqual(["Player 2", "Player 1", "Player 3"]);
    state.fail = false;
    fireEvent.click(screen.getByRole("button", { name: "Try again" }));
    await saved(state.puts, 2);
    await waitFor(() => expect(screen.queryByText(/wasn't saved/)).toBeNull());
    expect(state.order).toEqual(ids(2, 1, 3));
  });

  it("offers no moves when the order can't be read", async () => {
    const { state, fetch } = server();
    state.unread = true;
    await open(fetch);
    await screen.findByText(/order couldn't be read/);
    expect(screen.queryByRole("button", { name: /^Move (up|down):/ })).toBeNull();
  });

  it("sends a waiting order when the page is left", async () => {
    const { state, fetch } = server();
    await open(fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Move down: Player 1" }));
    await act(() => Promise.resolve(void window.dispatchEvent(new Event("pagehide"))));
    expect(state.puts).toEqual([ids(2, 1, 3)]);
  });

  it("sends a player taken off and put back to the end", async () => {
    await open(server(ids(3, 2, 1)).fetch);
    await waitFor(() => expect(names()).toEqual(["Player 3", "Player 2", "Player 1"]));
    const star = (): HTMLElement => screen.getByRole("button", { name: "Player 3 on my list" });
    fireEvent.click(star());
    await waitFor(() => expect(names()).toEqual(["Player 2", "Player 1"]), { timeout: 3000 });
    fireEvent.click(screen.getByRole("button", { name: "Tiers" }));
    fireEvent.click(star());
    fireEvent.click(screen.getByRole("button", { name: "My notes" }));
    await waitFor(() => expect(names()).toEqual(["Player 2", "Player 1", "Player 3"]), {
      timeout: 3000,
    });
  });
});
