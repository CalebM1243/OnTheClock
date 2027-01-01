/** The cheat sheet saved as a spreadsheet (#2070): the text of the file, and the button. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftContext } from "../src/core/api.gen";
import type { PlayerTag } from "../src/core/tags";
import { Sheet } from "../src/cheatsheet/CheatSheetApp";
import { SaveSheet } from "../src/cheatsheet/SaveSheet";
import { sheetFileName, sheetFileText, type SheetFile } from "../src/cheatsheet/sheet-file";
import type { Row } from "../src/cheatsheet/sheet";
import { rowsOf } from "../src/cheatsheet/sheet";
import sheetFixture from "./fixtures/sheet-12x16.json";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** A small CSV reader, as a spreadsheet reads it: quoted cells, doubled quotes. */
function readCsv(text: string): string[][] {
  const rows: string[][] = [[""]];
  let quoted = false;
  const put = (c: string): void => {
    const row = rows[rows.length - 1] ?? [];
    row[row.length - 1] = `${row[row.length - 1] ?? ""}${c}`;
  };
  const body = text.replace(/^\uFEFF/, "");
  for (let i = 0; i < body.length; i++) {
    const c = body[i] ?? "";
    if (quoted && c === '"' && body[i + 1] === '"') put(body[++i] ?? "");
    else if (c === '"') quoted = !quoted;
    else if (!quoted && c === ",") rows[rows.length - 1]?.push("");
    else if (!quoted && c === "\r" && body[i + 1] === "\n") {
      i++;
      rows.push([""]);
    } else put(c);
  }
  return rows.slice(0, -1);
}

const context = (slots: Record<string, number> = { QB: 1, RB: 2, WR: 2, TE: 1 }): DraftContext =>
  ({
    season: "2027",
    settings: { teams: 4, rounds: 8, draftType: "snake", reversalRound: 0 },
    slotToManagerId: {},
    tradedPicks: [],
    managers: [],
    roster: { slots, positionLimits: {} },
  }) as unknown as DraftContext;

const row = (name: string, more: Partial<Row> = {}): Row => ({
  id: name,
  name,
  position: "RB",
  team: "KC",
  value: 10,
  points: 200.04,
  price: null,
  bidUpTo: null,
  adp: 3.25,
  ...more,
});

const file = (more: Partial<SheetFile> = {}): SheetFile => ({
  rows: [row("Ann")],
  context: context(),
  standsIn: false,
  auction: false,
  tags: new Map(),
  ...more,
});

const COLUMNS = [
  "Rank",
  "Player",
  "Position",
  "NFL team",
  "Bye week",
  "Tier",
  "Projected points",
  "Average pick",
];

describe("the file", () => {
  it("starts with the UTF-8 mark and has the snake columns", () => {
    const text = sheetFileText(file({ rows: [row("Ann", { bye: 9 })] }));
    expect(text.startsWith("\uFEFF")).toBe(true);
    expect(readCsv(text)).toEqual([COLUMNS, ["1", "Ann", "RB", "KC", "9", "1", "200", "3.3"]]);
  });

  it("adds the price and the most to bid in an auction", () => {
    const rows = [row("Ann", { price: 41, bidUpTo: 47 }), row("Bo", { value: 1 })];
    const read = readCsv(sheetFileText(file({ rows, auction: true })));
    expect(read[0]).toEqual([...COLUMNS, "Price", "Most to bid"]);
    expect(read[1]?.slice(-2)).toEqual(["41", "47"]);
    expect(read[2]?.slice(-2)).toEqual(["", ""]);
  });

  it("leaves a number we don't have empty, never 0", () => {
    const rows = [row("Ann", { adp: null, team: null, points: 0 })];
    expect(readCsv(sheetFileText(file({ rows })))[1]).toEqual([
      "1",
      "Ann",
      "RB",
      "",
      "",
      "1",
      "",
      "",
    ]);
  });

  it("holds every player of the sheet, best first, past the tiers and the injured too", () => {
    const rows = Array.from({ length: 40 }, (_, i) => row(`p${i}`, { value: 100 - i }));
    const all = [
      ...rows,
      row("Hurt", { injury: "IR", value: 500 }),
      row("Kick", { position: "K" }),
    ];
    const read = readCsv(sheetFileText(file({ rows: all })));
    expect(read).toHaveLength(42); // the columns, forty and the injured one; no kickers here
    expect(read[1]?.slice(0, 2)).toEqual(["1", "Hurt"]);
    expect(read[1]?.[5]).toBe("");
    expect(read[41]?.[5]).toBe("");
  });

  it("puts your tag and note after the numbers, quoted, and no formula runs", () => {
    const note = '=1+1, he said "go"\nsecond line';
    const tags = new Map<string, PlayerTag>([
      ["Ann", { playerId: "Ann", tag: "target", note }],
      ["Bo", { playerId: "Bo", tag: null, note: "@home" }],
    ]);
    const rows = [row("Ann"), row("Bo", { value: 2 }), row("Cy, Jr.", { value: 1 })];
    const read = readCsv(sheetFileText(file({ rows, tags })));
    expect(read[0]?.slice(-2)).toEqual(["Your tag", "Your note"]);
    expect(read[1]?.slice(-2)).toEqual(["On my list", `'${note}`]);
    expect(read[2]?.slice(-2)).toEqual(["", "'@home"]);
    expect(read[3]?.[1]).toBe("Cy, Jr.");
    for (const start of ["=", "+", "-", "@"]) {
      const one = new Map([["Ann", { playerId: "Ann", tag: null, note: `${start}x` }]]);
      const read = readCsv(sheetFileText(file({ tags: one })));
      expect(read[1]?.at(-1)).toBe(`'${start}x`);
    }
  });

  it("is named for the day, and names no league", () => {
    expect(sheetFileName(new Date(2027, 7, 2, 23, 59))).toBe("handcuff-cheat-sheet-2027-08-02.csv");
  });
});

/** Press Save and hand back the file the page made. */
async function saved(): Promise<File> {
  const made: File[] = [];
  vi.stubGlobal("URL", {
    createObjectURL: (f: File) => {
      made.push(f);
      return "blob:x";
    },
    revokeObjectURL: () => undefined,
  });
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
  fireEvent.click(screen.getByRole("button", { name: "Save as a spreadsheet" }));
  await waitFor(() => expect(made).toHaveLength(1));
  return made[0] as File;
}

describe("the button", () => {
  it("reads back as the sheet's own rows, and isn't printed", async () => {
    const answer = {
      snapshot: { version: 1, picksMade: 0, context: context() },
      advice: { advice: { auction: null, advice: { options: [] } }, projections: {} },
      availability: null,
      noOddsBecause: null,
      board: sheetFixture.board,
    } as unknown as Parameters<typeof Sheet>[0]["made"]["sheet"];
    render(<Sheet made={{ sheet: answer, slot: 1, league: "Made Up League" }} />);
    const button = screen.getByRole("button", { name: "Save as a spreadsheet" });
    expect(button.className).toContain("cs-noprint");
    const made = await saved();
    expect(made.name).toMatch(/^handcuff-cheat-sheet-\d{4}-\d\d-\d\d\.csv$/);
    expect(made.type).toBe("text/csv");
    const text = await made.text();
    expect(text).not.toContain("Made Up League");
    const read = readCsv(text);
    const rows = rowsOf(answer.advice, answer.board);
    expect(read.length).toBeGreaterThan(100);
    const names = new Set(rows.map((r) => r.name));
    for (const line of read.slice(1)) expect(names.has(line[1] ?? "")).toBe(true);
    const onPage = [...document.querySelectorAll(".cs-pos .cs-player")];
    const inFile = new Set(read.map((line) => line[1]));
    for (const player of onPage) {
      const printed = player.textContent ?? "";
      expect([...inFile].some((name) => printed.includes(name ?? "?"))).toBe(true);
    }
  });

  it("opens the share menu where it takes files, and a closed menu saves nothing", async () => {
    const share = vi.fn(() => Promise.reject(new DOMException("no", "AbortError")));
    vi.stubGlobal("navigator", { canShare: () => true, share });
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click");
    render(<SaveSheet text={() => "a"} />);
    fireEvent.click(screen.getByRole("button", { name: "Save as a spreadsheet" }));
    await waitFor(() => expect(share).toHaveBeenCalledTimes(1));
    await Promise.resolve();
    expect(click).not.toHaveBeenCalled();
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("downloads where there is no share menu, or it fails", async () => {
    vi.stubGlobal("navigator", {
      canShare: () => true,
      share: () => Promise.reject(new Error("broken")),
    });
    render(<SaveSheet text={() => "a"} />);
    expect((await saved()).name).toContain(".csv");
  });

  it("says so when the browser can't", async () => {
    render(
      <SaveSheet
        text={() => {
          throw new Error("no");
        }}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Save as a spreadsheet" }));
    expect((await screen.findByRole("status")).textContent).toContain("couldn't save it");
  });
});
