// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { BoardPlayer } from "../src/core/api.gen";
import { tagsById, type PlayerTag, type TagKind } from "../src/core/tags";
import { keptHtml, type KeptSheet } from "../src/cheatsheet/kept-sheet";
import { loadListNames, type Server } from "../src/cheatsheet/load";
import { entryFacts, listOf, missingRows } from "../src/cheatsheet/my-list";
import { MyListBlock, MyListSwitch, useMyList } from "../src/cheatsheet/MyListBlock";
import type { Row } from "../src/cheatsheet/sheet";
import { sheetFileText } from "../src/cheatsheet/sheet-file";

afterEach(cleanup);

const row = (n: number, extra: Partial<Row> = {}): Row => ({
  id: `sleeper:${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  value: 100 - n,
  points: 100,
  price: null,
  bidUpTo: null,
  adp: n + 0.44,
  bye: 7,
  ...extra,
});
const ROWS = Array.from({ length: 50 }, (_, i) => row(i + 1));

const tag = (n: number, kind: TagKind = "target", extra: Partial<PlayerTag> = {}): PlayerTag => ({
  playerId: `sleeper:${n}`,
  tag: kind,
  note: "",
  ...extra,
});
const tags = (...list: PlayerTag[]) => tagsById(list);
const many = (n: number) => tags(...Array.from({ length: n }, (_, i) => tag(i + 1)));

const board = (n: number): BoardPlayer =>
  ({ playerId: `sleeper:${n}`, name: "Deep Stash", position: "WR", team: "DET", bye: 8 }) as never;

describe("the list", () => {
  it("is empty without one, and for avoided players and bare notes", () => {
    expect(listOf(tags(), ROWS).entries).toEqual([]);
    const none = tags(tag(1, "avoid"), { playerId: "sleeper:2", tag: null, note: "hm" });
    expect(listOf(none, ROWS)).toEqual({ entries: [], unknown: 0 });
  });

  it("goes by the set order first, then the sheet's own", () => {
    const set = tags(
      tag(1),
      tag(9, "watch", { place: 0 }),
      tag(4, "sleeper", { place: 1 }),
      tag(3),
    );
    expect(listOf(set, ROWS).entries.map((e) => e.name)).toEqual([
      "Player 9",
      "Player 4",
      "Player 1",
      "Player 3",
    ]);
  });

  it("holds one, 15 and 40 players", () => {
    for (const n of [1, 15, 40]) expect(listOf(many(n), ROWS).entries).toHaveLength(n);
  });

  it("cuts a note at 60 characters", () => {
    const [entry] = listOf(tags(tag(1, "target", { note: "a".repeat(80) })), ROWS).entries;
    expect(entry?.note).toBe(`${"a".repeat(60)}…`);
  });

  it("names a player who is off the sheet from the board, else counts him", () => {
    const set = tags(tag(1), tag(900), tag(901));
    const others = missingRows(set, ROWS, [board(900)]);
    const list = listOf(set, ROWS, others);
    expect(list.entries.map((e) => e.name)).toEqual(["Player 1", "Deep Stash"]);
    expect(list.unknown).toBe(1);
    expect(entryFacts(list.entries[1]!, false, "")).toBe("WR · DET · bye 8 · pick –");
  });

  it("says the average pick, or in an auction the price", () => {
    const [snake] = listOf(tags(tag(2)), ROWS).entries;
    expect(entryFacts(snake!, false, "")).toBe("RB · KC · bye 7 · pick 2.4");
    const priced = [row(2, { price: 31, bidUpTo: 36 })];
    const [auction] = listOf(tags(tag(2)), priced).entries;
    expect(entryFacts(auction!, true, "$31–$36")).toBe("RB · KC · bye 7 · $31–$36");
  });
});

describe("on the sheet", () => {
  const store = () => {
    const kept = new Map<string, string>();
    return {
      getItem: (k: string) => kept.get(k) ?? null,
      setItem: (k: string, v: string) => void kept.set(k, v),
    };
  };
  function Page(props: {
    readonly set: ReturnType<typeof tags>;
    readonly storage: ReturnType<typeof store>;
    readonly read?: () => Promise<readonly BoardPlayer[] | null>;
  }) {
    const mine = useMyList(props.set, ROWS, "2027", props.read, props.storage);
    return (
      <>
        <MyListSwitch mine={mine} />
        <MyListBlock mine={mine} auction={false} />
      </>
    );
  }

  it("shows nothing at all without a list", () => {
    const { container } = render(<Page set={tags()} storage={store()} />);
    expect(container.textContent).toBe("");
  });

  it("numbers the players, in two columns past 15", () => {
    const { container, rerender } = render(<Page set={many(15)} storage={store()} />);
    expect(container.querySelectorAll("li")).toHaveLength(15);
    expect(container.querySelector(".cs-mine")?.hasAttribute("data-two")).toBe(false);
    rerender(<Page set={many(16)} storage={store()} />);
    expect(container.querySelector(".cs-mine")?.hasAttribute("data-two")).toBe(true);
  });

  it("is left off by its switch, and stays off on this device", () => {
    const storage = store();
    render(<Page set={many(2)} storage={storage} />);
    fireEvent.click(screen.getByRole("checkbox", { name: "Print my list" }));
    expect(screen.queryByRole("heading", { name: "My list" })).toBeNull();
    cleanup();
    render(<Page set={many(2)} storage={storage} />);
    expect(screen.queryByRole("heading", { name: "My list" })).toBeNull();
  });

  it("reads the board only for a player who is not on the sheet", async () => {
    const read = vi.fn(() => Promise.resolve([board(900)]));
    render(<Page set={many(2)} storage={store()} read={read} />);
    expect(read).not.toHaveBeenCalled();
    cleanup();
    render(<Page set={tags(tag(900))} storage={store()} read={read} />);
    expect(await screen.findByText("Deep Stash")).toBeTruthy();
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("reads the season's board, and gives nothing when it can't", async () => {
    const urls: string[] = [];
    const server = (status: number): Server => ({
      fetch: (url) => {
        urls.push(url);
        return Promise.resolve({ status, json: () => Promise.resolve({ players: [] }) });
      },
      baseUrl: "https://s",
      token: "t",
      sleep: () => Promise.resolve(),
    });
    expect(await loadListNames(server(200), "2027")).toEqual([]);
    expect(urls[0]).toBe("https://s/api/v1/board?season=2027");
    expect(await loadListNames(server(409), "2027")).toBeNull();
  });
});

describe("the files", () => {
  const context = {
    settings: { teams: 12 },
    roster: { slots: { RB: 2 } },
  } as never;

  it("gives the spreadsheet a column with the number, only when there is a list", () => {
    const base = {
      rows: ROWS.slice(0, 3),
      context,
      standsIn: false,
      auction: false,
      tags: tags(),
    };
    expect(sheetFileText(base)).not.toContain("My list");
    const lines = sheetFileText({ ...base, listOrder: ["sleeper:3", "sleeper:1"] }).split("\r\n");
    expect(lines[0]).toContain("My list");
    expect(lines.find((l) => l.includes("Player 3"))?.endsWith(",1")).toBe(true);
    expect(lines.find((l) => l.includes("Player 1"))?.endsWith(",2")).toBe(true);
    expect(lines.find((l) => l.includes("Player 2"))?.endsWith(",")).toBe(true);
  });

  const kept: KeptSheet = {
    title: "T",
    facts: [],
    made: "today",
    auction: false,
    groups: [],
    windows: [],
    placed: [],
    notes: [],
    file: { name: "a.csv", text: "" },
    markOf: () => undefined,
  };

  it("writes the list into the kept page, escaped, and nothing without one", () => {
    expect(keptHtml(kept)).not.toContain("My list");
    const set = tags(tag(1, "target", { note: "<b>" }), tag(900));
    const html = keptHtml({ ...kept, mine: listOf(set, ROWS) });
    expect(html).toContain('<a href="#mine">List</a>');
    expect(html).toContain("Player 1");
    expect(html).toContain("&lt;b&gt;");
    expect(html).toContain("1 more player on your list isn&#39;t known here.");
  });
});
