/** A name in a sentence opens the player's view, and so does every picture on the League
 * pages (issue #2000). */
import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { ComponentChildren } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ClaimsLine } from "../src/league/ClaimsLine";
import { CompareTable } from "../src/league/ComparePanel";
import { Faces } from "../src/league/faces";
import { OverRosterCard } from "../src/league/OverRosterCard";
import { WhatChanged } from "../src/league/what-changed";
import { PlayerOpener, TapName, withNames } from "../src/player/Tap";

vi.mock("../src/player/PlayerSheet", () => ({
  PlayerSheet: (props: { player: { playerId: string }; from: HTMLElement }) => (
    <dialog class="otv" open data-testid="view" data-from={props.from.textContent}>
      {props.player.playerId}
      <TapName player={{ playerId: "9", name: "Inside", position: null, team: null }} />
    </dialog>
  ),
}));

afterEach(cleanup);

const man = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "ATL",
});

const open = (children: ComponentChildren) =>
  render(<PlayerOpener platform="sleeper">{children}</PlayerOpener>);

/** Presses the one button of that player and waits for the view to name him. */
async function opens(container: Element, playerId: string): Promise<void> {
  const buttons = container.querySelectorAll<HTMLElement>(`[data-player="${playerId}"]`);
  expect(buttons).toHaveLength(1);
  fireEvent.click(buttons[0] as HTMLElement);
  await waitFor(() => expect(screen.getByTestId("view").textContent).toContain(playerId));
}

describe("TapName", () => {
  it("is a button that opens him, by click or keyboard", async () => {
    for (const press of [
      (el: HTMLElement) => fireEvent.click(el),
      (el: HTMLElement) => fireEvent.keyDown(el, { key: "Enter" }),
      (el: HTMLElement) => fireEvent.keyDown(el, { key: " " }),
    ]) {
      open(<TapName player={man("1", "Bijan Robinson")} />);
      const button = screen.getByRole("button", { name: "Bijan Robinson" });
      expect(button.getAttribute("aria-haspopup")).toBe("dialog");
      expect(button.tabIndex).toBe(0);
      press(button);
      expect((await screen.findByTestId("view")).textContent).toContain("1");
      cleanup();
    }
  });

  it("is plain text without an opener or an id", () => {
    render(<TapName player={man("1", "Bijan Robinson")} />);
    open(<TapName player={man("", "Drake London")} />);
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.body.textContent).toContain("Bijan RobinsonDrake London");
  });

  it("keeps the page's button as the way back when a name inside the view is pressed", async () => {
    open(<TapName player={man("1", "Bijan Robinson")} />);
    fireEvent.click(screen.getByRole("button", { name: "Bijan Robinson" }));
    fireEvent.click(await screen.findByRole("button", { name: "Inside" }));
    await waitFor(() => expect(screen.getByTestId("view").textContent).toContain("9"));
    expect(screen.getByTestId("view").dataset["from"]).toBe("Bijan Robinson");
  });

  it("makes only the names it is given buttons, the longer first", () => {
    const text = "Start Josh Allenby, sit Josh Allen.";
    const { container } = open(
      <p>{withNames(text, [man("1", "Josh Allen"), man("2", "Josh Allenby"), null])}</p>,
    );
    expect(container.textContent).toBe(text);
    const ids = [...container.querySelectorAll("[data-player]")].map((b) =>
      b.getAttribute("data-player"),
    );
    expect(ids).toEqual(["2", "1"]);
  });
});

describe("League pages", () => {
  it("claim results open the player claimed and the one dropped", async () => {
    const claim = { player: man("1", "Won Guy"), dropped: man("2", "Gone Guy") };
    const { container } = open(<ClaimsLine now={0} results={oneClaim(claim)} />);
    await opens(container, "1");
    await opens(container, "2");
  });

  it("a roster over its limit opens whom to drop", async () => {
    const over = { count: 1, drop: [man("3", "Extra Guy")], ir: [], taxi: [], pickupsOnly: false };
    await opens(open(<OverRosterCard over={over} go={undefined} />).container, "3");
  });

  it("a comparison's headings open both", async () => {
    const of = { players: [man("4", "One"), man("5", "Two")], rows: [], verdict: "" };
    const { container } = open(
      <CompareTable of={of as unknown as Parameters<typeof CompareTable>[0]["of"]} />,
    );
    await opens(container, "4");
    await opens(container, "5");
  });

  it("the pictures beside a move open each player", async () => {
    const { container } = open(
      <Faces names={["One", "Two"]} players={[man("6", "One"), man("7", "Two")]} />,
    );
    await opens(container, "6");
    await opens(container, "7");
  });

  it("what is new names players who open", async () => {
    const news = {
      since: 0,
      items: [{ key: "k", text: "start One", target: "t", who: [man("8", "One")] }],
    };
    const { container } = open(<WhatChanged news={news} now={1} onDismiss={() => undefined} />);
    await opens(container, "8");
  });
});

function oneClaim(claim: { player: ReturnType<typeof man>; dropped: ReturnType<typeof man> }) {
  const claims = [{ ...claim, won: true, bid: 3, winner: null, winnerBid: null }];
  return { until: "2027-01-01T00:00:00Z", ranAt: "2026-12-30T00:00:00Z", claims };
}

/** Where a League file may draw a picture that opens nobody, and why. */
const BARE_PICTURES: Readonly<Record<string, string>> = {
  "AllLeagues.tsx": "the whole card is a link to that league, whose page then opens him",
  "CompareAny.tsx": "the tile picks him; a Tap is laid over the picture",
  "TradePicker.tsx": "the whole tile picks him for the trade; once chosen, his row opens him",
  "WeeksAhead.tsx": "the byes stand in the summary that opens the week: no button inside one",
  "YourPlayers.tsx":
    "the row is a summary, and its player may be of another league and site than the view reads",
};

it("no League page draws a player's picture that doesn't open him", () => {
  const league = join(import.meta.dirname, "../src/league");
  const bare = readdirSync(league).filter((file) => {
    if (!file.endsWith(".tsx")) return false;
    // A picture handed to Tap to draw is inside it.
    const source = readFileSync(join(league, file), "utf8").replace(/pic=\{<Pic\b[^}]*\/>\}/g, "");
    return /<(Pic|PlayerPic)\b/.test(source);
  });
  expect(bare.sort()).toEqual(Object.keys(BARE_PICTURES).sort());
});
