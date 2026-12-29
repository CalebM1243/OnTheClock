/** The player view in a draft (#1376): drafted players open it with no request; it goes
 * when the person's turn starts; the extension's rows stay as they were. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RecentPickOut } from "../src/core/api.gen";
import { DraftPlayers, tappedPick } from "../src/player/draft-players";
import { Picks, PlayerList } from "../src/practice/Board";
import { useTeamSheet } from "../src/ui/MyTeam";

const fetched = vi.fn(() => Promise.reject(new Error("the view must not ask the server")));
beforeEach(() => vi.stubGlobal("fetch", fetched));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  expect(fetched).not.toHaveBeenCalled();
});

const PICK: RecentPickOut = {
  pickNo: 14,
  round: 2,
  team: "Punt Intended",
  isYou: false,
  kept: false,
  name: "Ann Runner",
  nflTeam: "DET",
  playerId: "77",
  position: "RB",
  price: null,
};
const OPEN = { name: "Ann Runner, player details" };

function Panel(props: { readonly myTurn: boolean }) {
  useTeamSheet("sheet", props.myTurn, true);
  return null;
}

const room = (myTurn: boolean) => (
  <DraftPlayers place="left">
    <Panel myTurn={myTurn} />
    <Picks title="Latest picks" picks={[PICK]} teams={12} />
  </DraftPlayers>
);

describe("the player view in a draft", () => {
  it("says where a drafted player went", async () => {
    render(room(false));
    fireEvent.click(screen.getByRole("button", OPEN));
    const sheet = await waitFor(() => screen.getByRole("dialog"));
    expect(sheet.getAttribute("data-place")).toBe("left");
    expect(sheet.textContent).toContain("Pick2.02 Punt Intended");
    expect(sheet.textContent).not.toContain("Overall");
  });

  it("says the price in an auction, and 'your team' for your own", () => {
    const own = tappedPick({ ...PICK, price: 25, isYou: true }, 12);
    expect(own.facts?.tiles).toEqual([{ name: "Paid", value: "$25", under: "your team" }]);
  });

  it("closes by itself when your turn starts, and can be opened again during it", async () => {
    const { rerender } = render(room(false));
    fireEvent.click(screen.getByRole("button", OPEN));
    await waitFor(() => screen.getByRole("dialog"));
    rerender(room(true));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    fireEvent.click(screen.getByRole("button", OPEN));
    await waitFor(() => screen.getByRole("dialog"));
  });

  it("stays open while the page draws itself again", async () => {
    const { rerender } = render(room(false));
    fireEvent.click(screen.getByRole("button", OPEN));
    const sheet = await waitFor(() => screen.getByRole("dialog"));
    rerender(room(false));
    expect(screen.getByRole("dialog")).toBe(sheet);
  });

  it("leaves an available player's row to drafting him", () => {
    const onPick = vi.fn();
    render(
      <DraftPlayers place="left">
        <PlayerList
          players={[{ playerId: "77", name: "Ann Runner", position: "RB", nflTeam: "DET", adp: 3 }]}
          canPick
          action="Draft"
          onPick={onPick}
        />
      </DraftPlayers>,
    );
    // Only his picture opens him.
    expect(screen.getByRole("button", OPEN).getAttribute("data-alone")).toBe("true");
    fireEvent.click(screen.getByRole("button", { name: "Draft Ann Runner" }));
    expect(onPick).toHaveBeenCalled();
  });
});
