// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FreePlayerOut, FreePlayersAnswer, LineupHoleOut } from "../src/core/api.gen";
import { FixRow } from "../src/league/fix-row";
import { forgetFree } from "../src/league/free-load";
import type { LeagueFetch } from "../src/league/load";
import { DROP_UNPLAYED } from "../src/league/spot-move";
import { takeAsked } from "../src/league/still-free";

afterEach(() => {
  cleanup();
  forgetFree();
  takeAsked();
});

const MONDAY = "2027-11-15T19:15:00-05:00";
const NOBODY = "No one on your bench fits.";

const player = (name: string, injury: string | null = null) => ({
  playerId: name,
  name,
  position: "K",
  team: "MIA",
  injury,
  perGame: 7,
  projected: 7,
  counted: null,
  averaged: false,
  statusChanged: false,
  updatedAt: null,
  high: 12,
  low: 3,
});

const free = (name: string): FreePlayerOut => ({
  player: player(name),
  thisWeek: 5.1,
  ahead: 20,
  addable: "now",
  gain: null,
  drop: null,
  toIr: null,
  clearsFloor: null,
  kickoff: MONDAY,
  state: "ahead",
});

const answer = (players: FreePlayerOut[]): FreePlayersAnswer => ({
  week: 10,
  weeks: 4,
  position: "K",
  players,
  positions: ["K"],
  projectionsAt: null,
  inPlay: true,
});

const asking = (body: FreePlayersAnswer) => ({
  serverUrl: "https://s",
  token: "t",
  platform: "espn" as const,
  leagueId: "12",
  username: null,
  fetch: (() =>
    Promise.resolve({
      ok: true,
      status: 200,
      json: () => Promise.resolve(body),
    })) as unknown as LeagueFetch,
});

const BYE: LineupHoleOut = {
  slot: "K",
  player: player("Teo Norwood"),
  reason: "bye",
  fix: null,
};

const said = (node: Element) => (node.textContent ?? "").replace(/\s+/g, " ").trim();

describe("a spot to fix in one row", () => {
  it("shows the man, his reason and the free player, marked Free", async () => {
    const { container } = render(
      <FixRow
        hole={BYE}
        goal="win"
        words={NOBODY}
        asking={asking(answer([free("Hollis Birch")]))}
      />,
    );
    expect(await screen.findByText("Hollis Birch")).toBeTruthy();
    expect(said(container)).toContain("Fix K: Teo Norwood");
    expect(screen.getByText("Bye")).toBeTruthy();
    expect(screen.getByText("Free")).toBeTruthy();
    expect(said(container)).toContain("5.1 pts");
    expect(said(container)).not.toContain(NOBODY);
  });

  it("names nobody where nobody free still plays", async () => {
    const { container } = render(
      <FixRow hole={BYE} goal="win" words={NOBODY} asking={asking(answer([]))} />,
    );
    expect(await screen.findByText(/Nobody free|No free/i)).toBeTruthy();
    expect(said(container)).toContain(NOBODY);
    expect(screen.queryByText("Free")).toBeNull();
  });

  it.each([
    ["on a bye", { onBye: true }, false, "Drop Teo Norwood: he is on a bye."],
    ["ruled out", { reason: "Out" }, false, "Drop Teo Norwood: he is out."],
    ["on a bye and locked himself", { onBye: true }, true, DROP_UNPLAYED],
    ["with no projection only", { reason: "no game or no points projected" }, false, DROP_UNPLAYED],
  ])("says whom to drop for a player %s (#3074)", async (_, extra, locked, words) => {
    const hole = { ...BYE, ...extra, player: { ...BYE.player!, locked } };
    render(
      <FixRow
        hole={hole}
        goal="win"
        words={NOBODY}
        asking={asking(answer([free("Hollis Birch")]))}
      />,
    );
    expect(await screen.findByText(words)).toBeTruthy();
  });

  it("names no drop when nobody free still plays", async () => {
    const { container } = render(
      <FixRow hole={BYE} goal="win" words={NOBODY} asking={asking(answer([]))} />,
    );
    await screen.findByText(/Nobody free|No free/i);
    expect(said(container)).not.toContain("Drop");
  });

  it("opens Waivers from its link", async () => {
    const onMore = vi.fn();
    render(
      <FixRow
        hole={BYE}
        goal="win"
        words={NOBODY}
        onMore={onMore}
        asking={asking(answer([free("Hollis Birch")]))}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "More free kickers" }));
    expect(onMore).toHaveBeenCalled();
    expect(takeAsked()).toEqual({ position: "K" });
  });

  it("stands on its words where there is no list of free players", () => {
    const { container } = render(<FixRow hole={BYE} goal="win" words={NOBODY} />);
    expect(said(container)).toContain(NOBODY);
    expect(screen.queryByRole("button", { name: /free/i })).toBeNull();
  });

  it("says an empty spot and shows an injured man's one tag", () => {
    const empty = render(
      <FixRow hole={{ ...BYE, player: null, reason: "empty" }} goal="win" words={NOBODY} />,
    );
    expect(said(empty.container)).toContain("Fill K: the spot is empty");
    cleanup();
    const hurt: LineupHoleOut = { ...BYE, player: player("Ivan", "Out"), reason: "Out" };
    const { container } = render(<FixRow hole={hurt} goal="win" words={NOBODY} />);
    expect(container.querySelectorAll(".op-injury")).toHaveLength(1);
    expect(container.querySelectorAll(".otl-tag")).toHaveLength(0);
  });
});
