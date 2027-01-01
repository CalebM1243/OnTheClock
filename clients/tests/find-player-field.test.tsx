/** "Find a player" at the top of each page under Players (#3154): site search with players
 * only, opening his view over the page. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { FindPlayer } from "../src/site/FindPlayer";
import { showJump } from "../src/site/Jump";
import { nameFinder, type NameRow } from "../src/site/find-names";
import { playersFor } from "../src/site/jump-players";
import { rememberOpened } from "../src/site/lately";

const ROWS: readonly NameRow[] = [
  ["1", "Casey Fielder", "WR", "CIN"],
  ["2", "Lineu Smith", "TE", "DAL"],
];
const CASEY = { playerId: "1", name: "Casey Fielder", position: "WR", team: "CIN" };

/** Answers the list of names, and anything else as nothing found. */
const answers = (names: Response | Error) =>
  vi.fn((url: string) => {
    if (!url.includes("/players/names"))
      return Promise.resolve(new Response("{}", { status: 404 }));
    return names instanceof Error ? Promise.reject(names) : Promise.resolve(names);
  });
const list = (): Response => new Response(JSON.stringify({ players: ROWS }), { status: 200 });

beforeEach(() => localStorage.clear());
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  document.body.replaceChildren();
});

describe("players only", () => {
  const rows = (typed: string, lately = [{ ...CASEY, platform: "sleeper" as const }]) =>
    playersFor({ typed, find: nameFinder(ROWS), lately, store: localStorage });

  it("lists no page, whatever is typed", () => {
    // "line" begins Lineup, which the whole search puts first.
    expect(rows("line").map((row) => row.label)).toEqual(["Lineu Smith"]);
    expect(rows("standings")).toEqual([]);
  });

  it("starts with who was opened lately, but no other site's number", () => {
    expect(rows("").map((row) => [row.label, row.head])).toEqual([
      ["Casey Fielder", "Opened lately"],
    ]);
    expect(rows("", [{ ...CASEY, platform: "espn" as never }])).toEqual([]);
  });
});

describe("the box", () => {
  const box = (): Promise<HTMLElement> => screen.findByRole("combobox", { name: "Find a player" });

  it("hands over the player chosen with Enter, once it has closed", async () => {
    vi.stubGlobal("fetch", answers(list()));
    const picked = vi.fn();
    showJump(document, picked);
    expect(screen.getByText("Type a few letters of a name.")).toBeTruthy();
    fireEvent.input(await box(), { target: { value: "fielder" } });
    await waitFor(() => expect(screen.getByRole("option")).toBeTruthy());
    fireEvent.keyDown(await box(), { key: "Enter" });
    await waitFor(() => expect(picked).toHaveBeenCalledTimes(1));
    expect(picked.mock.calls[0]?.[0]).toMatchObject(CASEY);
    expect(document.querySelector(".ot-jump")).toBeNull();
  });

  it("says so when nobody fits, and when the names didn't load", async () => {
    vi.stubGlobal("fetch", answers(list()));
    showJump(document, () => undefined);
    fireEvent.input(await box(), { target: { value: "standings" } });
    await waitFor(() => expect(screen.getByText("No player by that name.")).toBeTruthy());
    document.body.replaceChildren();
    localStorage.clear();
    vi.stubGlobal("fetch", answers(new TypeError("offline")));
    showJump(document, () => undefined);
    fireEvent.input(await box(), { target: { value: "fielder" } });
    await waitFor(() => expect(screen.getByText(/The players didn't load/)).toBeTruthy());
  });
});

describe("the field on the page", () => {
  it("opens his view over the page, without a league too", async () => {
    const sent = answers(list());
    vi.stubGlobal("fetch", sent);
    rememberOpened(localStorage, { ...CASEY, platform: "sleeper" });
    render(<FindPlayer />);
    fireEvent.click(screen.getByRole("button", { name: "Find a player" }));
    const row = await screen.findByRole("option", undefined, { timeout: 5000 });
    fireEvent.click(row);
    await waitFor(() => expect(document.querySelector("dialog.otv")).not.toBeNull(), {
      timeout: 5000,
    });
    expect(document.querySelector("#otv-name")?.textContent).toContain("Casey Fielder");
    // No league is chosen: his season is asked for without one.
    const asked = (): readonly string[] => sent.mock.calls.map(([url]) => url);
    await waitFor(() =>
      expect(asked().filter((url) => url.endsWith("/players/1"))).toHaveLength(1),
    );
    expect(asked().some((url) => url.includes("/leagues/"))).toBe(false);
  });
});
