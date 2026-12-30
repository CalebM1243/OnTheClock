// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FreePlayerOut, FreePlayersAnswer, WaiverAdvice } from "../src/core/api.gen";
import { forgetFree } from "../src/league/free-load";
import { FreePlayers } from "../src/league/FreePlayers";
import { playsWhen } from "../src/league/free-groups";
import type { LeagueFetch } from "../src/league/load";
import { askFree, hasStillFree, stillFreeLine, takeAsked } from "../src/league/still-free";
import { FixRow } from "../src/league/fix-row";

afterEach(() => {
  cleanup();
  forgetFree();
  takeAsked();
  vi.useRealTimers();
});

const MONDAY = "2027-11-15T19:15:00-05:00";

const row = (name: string, over: Partial<FreePlayerOut> = {}, position = "K"): FreePlayerOut => ({
  player: {
    playerId: name,
    name,
    position,
    team: "MIA",
    injury: null,
    perGame: 7,
    projected: 7,
    counted: null,
    averaged: false,
    statusChanged: false,
    updatedAt: null,
  },
  thisWeek: 5.1,
  ahead: 20,
  addable: "now",
  gain: null,
  drop: null,
  toIr: null,
  clearsFloor: null,
  kickoff: MONDAY,
  state: "ahead",
  ...over,
});

const answer = (players: FreePlayerOut[], inPlay = true): FreePlayersAnswer => ({
  week: 10,
  weeks: 4,
  position: "K",
  players,
  positions: ["K"],
  projectionsAt: null,
  inPlay,
});

const PLAYED = row("Cole Early", { state: "started", thisWeek: 8.9 });
const ON_BYE = row("Ben Off", { state: "bye", kickoff: null, thisWeek: 0 });

describe("the line under a spot nobody fits", () => {
  it("names the best who can still play and be added now", () => {
    const found = stillFreeLine(
      answer([
        PLAYED,
        row("On Waivers", { addable: "claim", thisWeek: 9 }),
        row("Low Man", { thisWeek: 4 }),
        row("Hollis Birch"),
      ]),
      "K",
    );
    expect(found?.text).toMatch(/^Free and still to play: Hollis Birch \(K, MIA\), \w{3} /);
    expect(found?.link).toBe("More free kickers");
  });

  it("says so when nobody is left", () => {
    expect(stillFreeLine(answer([PLAYED, ON_BYE]), "K")?.text).toBe(
      "No free kicker still plays this week.",
    );
    expect(stillFreeLine(answer([]), "DEF")?.text).toBe("No free defense still plays this week.");
  });

  it("takes any position a flex spot does", () => {
    const found = stillFreeLine(answer([row("Kit Back", {}, "RB"), row("Hollis Birch")]), "FLEX");
    expect(found?.text).toContain("Kit Back (RB, MIA)");
    expect(found?.link).toBe("More free players");
  });

  it("says nothing outside the week's games, or for a spot the list can't fill", () => {
    expect(stillFreeLine(answer([row("Hollis Birch")], false), "K")).toBeNull();
    expect(stillFreeLine(answer([row("Hollis Birch")]), "LB")).toBeNull();
  });

  it("is left out of the leagues that have no use for it", () => {
    const advice = { bestBall: false, addsOff: false, guillotine: null } as WaiverAdvice;
    expect(hasStillFree(advice, "espn")).toBe(true);
    expect(hasStillFree(advice, "yahoo")).toBe(false);
    expect(hasStillFree(null, "espn")).toBe(false);
    expect(hasStillFree({ ...advice, bestBall: true }, "sleeper")).toBe(false);
    expect(hasStillFree({ ...advice, addsOff: true }, "sleeper")).toBe(false);
  });
});

function server(body: FreePlayersAnswer) {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    return Promise.resolve({ ok: true, status: 200, json: () => Promise.resolve(body) });
  }) as unknown as LeagueFetch;
  return { fetch, asked };
}

const ASKING = {
  serverUrl: "https://s",
  token: "t",
  platform: "espn",
  leagueId: "12",
  username: null,
} as const;

describe("on the page", () => {
  it("reads the spot's position and opens Waivers there", async () => {
    const { fetch, asked } = server(answer([row("Hollis Birch")]));
    const open = vi.fn();
    render(
      <FixRow
        hole={{ slot: "K", player: null, reason: "empty", fix: null }}
        goal="win"
        words="No one on your bench fits."
        asking={{ ...ASKING, fetch }}
        onMore={open}
      />,
    );
    fireEvent.click(await screen.findByRole("button", { name: "More free kickers" }));
    expect(open).toHaveBeenCalled();
    expect(asked[0]).toContain("/free?position=K");
    expect(takeAsked()).toEqual({ position: "K" });
  });

  it("lists only those still to play when asked from a spot, with the rest a switch away", async () => {
    const { fetch, asked } = server(answer([row("Hollis Birch"), PLAYED, ON_BYE]));
    askFree("K");
    render(<FreePlayers {...ASKING} fetch={fetch} />);
    const only = await screen.findByRole("checkbox", { name: "Still to play this week" });
    expect((only as HTMLInputElement).checked).toBe(true);
    expect(asked.some((url) => url.includes("position=K"))).toBe(true);
    expect(screen.queryByText("Cole Early")).toBeNull();
    fireEvent.click(only);
    await waitFor(() => expect(screen.getByText("Cole Early")).toBeTruthy());
    const rows = screen.getAllByRole("listitem").map((item) => item.textContent ?? "");
    // No points promised from a game that has started, or from a bye.
    expect(rows.find((text) => text.includes("Cole Early"))).not.toContain("8.9");
    expect(rows.find((text) => text.includes("Ben Off"))).toContain("Bye");
    // Those done for the week are said in words and stand last.
    expect(rows[0]).toContain("Hollis Birch");
    expect(rows.find((text) => text.includes("Cole Early"))).toMatch(/Played|Playing/);
  });

  it("has no switch outside the week's games", async () => {
    const { fetch } = server(answer([row("Hollis Birch")], false));
    render(<FreePlayers {...ASKING} fetch={fetch} />);
    await screen.findByText("Hollis Birch");
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("says when a player plays", () => {
    const kickoff = Date.parse(MONDAY);
    const started = row("A", { state: "started" });
    expect(playsWhen(started, kickoff + 60_000)).toBe("Playing now, too late for this week");
    expect(playsWhen(started, kickoff + 5 * 3_600_000)).toBe("Played");
    expect(playsWhen(ON_BYE, kickoff)).toBe("Bye");
    expect(playsWhen(row("A", { state: "unknown", kickoff: null }), kickoff)).toBe("");
    expect(playsWhen(row("A"), kickoff)).toMatch(/^\w{3} \d{1,2}:15/);
  });
});
