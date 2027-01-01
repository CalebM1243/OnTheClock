/** The tier list's value chart, its large first tier, and the colors behind its rows. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Tier } from "../src/board/model";
import { stripTiers, tierHeadId, TierStrip } from "../src/board/TierStrip";
import { TiersView, type NoteActions } from "../src/board/views";
import type { BoardOut, BoardPlayer } from "../src/core/api.gen";
import { teamColor, teamWash } from "../src/ui/team-colors";

afterEach(cleanup);

const player = (n: number, tier: number, value = 200 - n): BoardPlayer => ({
  playerId: `sleeper:${n}`,
  name: `Player ${n}`,
  position: "RB",
  team: "KC",
  points: 300 - n,
  value,
  valueRank: n,
  overallTier: tier,
  positionTier: tier,
  adp: n,
  adpGap: 0,
  label: null,
  adpChange: null,
  injury: null,
  bye: null,
});
const tier = (number: number, size: number): Tier => ({
  number,
  players: Array.from({ length: size }, (_, i) => player(number * 100 + i, number)),
});
const notes: NoteActions = {
  byId: new Map(),
  save: () => Promise.resolve(true),
  readFailed: false,
  readAll: () => Promise.resolve(null),
  restore: () => Promise.resolve({ done: 0, failed: null }),
};
const board = (players: readonly BoardPlayer[]): BoardOut => ({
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
  players: [...players],
});

describe("the value chart", () => {
  it("stops at ten tiers or 90 players, and never shows the injured", () => {
    expect(stripTiers(Array.from({ length: 14 }, (_, i) => tier(i + 1, 2)))).toHaveLength(10);
    expect(stripTiers([tier(1, 40), tier(2, 40), tier(3, 40)])).toHaveLength(2);
    expect(stripTiers([tier(1, 2), tier(2, 2), tier(0, 5)])).toHaveLength(2);
  });

  it("has a named button for each tier that moves the focus to its heading", () => {
    const head = document.createElement("h3");
    head.id = tierHeadId(2);
    head.tabIndex = -1;
    head.scrollIntoView = vi.fn();
    const tiers = document.createElement("div");
    const section = document.createElement("section");
    section.className = "otb-tier";
    section.append(head);
    tiers.append(section);
    document.body.append(tiers);
    render(<TierStrip tiers={[tier(1, 1), tier(2, 3)]} />);
    expect(screen.getByRole("button", { name: "Tier 1, 1 player" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Tier 2, 3 players" }));
    expect(document.activeElement).toBe(head);
    expect(head.scrollIntoView).toHaveBeenCalled();
    // Every tier is drawn first, or Safari lands short of the one asked for.
    expect(tiers.hasAttribute("data-jumped")).toBe(true);
    tiers.remove();
  });

  it("is not drawn for one tier, or while searching", () => {
    render(<TierStrip tiers={[tier(1, 3)]} />);
    expect(screen.queryByRole("group", { name: "Go to a tier" })).toBeNull();
    cleanup();
    render(<TiersView board={board([player(1, 1), player(2, 2)])} notes={notes} />);
    expect(screen.getByRole("group", { name: "Go to a tier" })).toBeTruthy();
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "player" } });
    expect(screen.queryByRole("group", { name: "Go to a tier" })).toBeNull();
  });
});

describe("a tier's heading", () => {
  it("is read with a pause between its name, its size and the gap", () => {
    const { container } = render(
      <TiersView board={board([player(1, 1), player(2, 1), player(50, 2)])} notes={notes} />,
    );
    const head = container.querySelector(`#${tierHeadId(1)}`);
    expect(head?.textContent).toMatch(/^Tier 1, 2 players, /);
  });
});

describe("the first tier", () => {
  it("gets large cards only when it has three players or fewer", () => {
    const top = (n: number): boolean => {
      cleanup();
      const { container } = render(
        <TiersView
          board={board([...Array.from({ length: n }, (_, i) => player(i + 1, 1)), player(50, 2)])}
          notes={notes}
        />,
      );
      return container.querySelector(".otb-tier-top") !== null;
    };
    expect(top(3)).toBe(true);
    expect(top(4)).toBe(false);
  });
});

/** The share of the team's color where words sit, on both page colors. */
describe("words on a team's color", () => {
  const hex = (c: string): number[] => [1, 3, 5].map((i) => parseInt(c.slice(i, i + 2), 16));
  const light = (c: readonly number[]): number =>
    c
      .map((v) => (v / 255 <= 0.03928 ? v / 255 / 12.92 : ((v / 255 + 0.055) / 1.055) ** 2.4))
      .reduce((sum, v, i) => sum + v * ([0.2126, 0.7152, 0.0722][i] ?? 0), 0);
  const ratio = (a: readonly number[], b: readonly number[]): number => {
    const [hi, lo] = [light(a), light(b)].sort((x, y) => y - x);
    return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05);
  };
  const TEAMS =
    "ARI ATL BAL BUF CAR CHI CIN CLE DAL DEN DET GB HOU IND JAX KC LAC LAR LV MIA MIN NE NO NYG NYJ PHI PIT SEA SF TB TEN WAS";
  it.each([
    ["dark", "#261b17", "#f8f1e6", "#e4d8c8"],
    ["light", "#fffdf9", "#2a1911", "#443228"],
  ])("read at 4.5:1 for every team (%s)", (_, surface, text, text2) => {
    for (const team of TEAMS.split(" ")) {
      const on = (share: number): number[] =>
        hex(teamWash(team)).map((v, i) => v * share + (hex(surface)[i] ?? 0) * (1 - share));
      expect(ratio(hex(text), on(0.58)), team).toBeGreaterThanOrEqual(4.5);
      expect(ratio(hex(text2), on(0.43)), team).toBeGreaterThanOrEqual(4.5);
    }
  });

  it("falls back to the team's own color, and to a neutral one with no team", () => {
    expect(teamWash("KC")).toBe(teamColor("KC").fill);
    expect(teamWash(null)).toBe(teamColor(null).fill);
  });
});
