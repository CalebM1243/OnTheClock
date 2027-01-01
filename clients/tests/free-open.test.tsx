/** Any free player opens in place (#2953): why he would or wouldn't help, his last games,
 * this week's one and the way to his page. */
import { cleanup, fireEvent, render, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FreePlayerOut, FreePlayersAnswer, PlayerView } from "../src/core/api.gen";
import { forgetLately } from "../src/league/FreeLately";
import { FreePlayers } from "../src/league/FreePlayers";
import { forgetFree } from "../src/league/free-load";
import type { LeagueFetch } from "../src/league/load";
import { PlayerOpener } from "../src/player/Tap";

afterEach(() => {
  cleanup();
  forgetFree();
  forgetLately();
  vi.useRealTimers();
});

const row = (name: string, over: Partial<FreePlayerOut> = {}): FreePlayerOut => ({
  player: {
    playerId: name,
    name,
    position: "RB",
    team: "PIT",
    injury: null,
    perGame: 8,
    projected: 9.4,
    counted: null,
    averaged: false,
    statusChanged: false,
    updatedAt: null,
  },
  thisWeek: 9.4,
  ahead: 36,
  addable: "now",
  gain: -1,
  drop: null,
  toIr: null,
  clearsFloor: null,
  kickoff: null,
  state: "unknown",
  ...over,
});

const answer = (players: FreePlayerOut[]): FreePlayersAnswer => ({
  week: 5,
  weeks: 4,
  position: null,
  players,
  positions: ["RB"],
  projectionsAt: null,
  inPlay: false,
});

const view = (games: number): PlayerView =>
  ({
    playerId: "x",
    opponents: {},
    byeWeek: 3,
    matchup: { opponent: "GB", home: false, kickoff: "2026-10-11T17:00:00Z" },
    games: Array.from({ length: games }, (_, i) => ({ week: i + 1, points: 10 + i, bye: false })),
    season: null,
    ahead: { week: 5, weeks: [{ week: 5, points: 11.5 }] },
  }) as unknown as PlayerView;

const reply = (status: number, body: unknown) =>
  Promise.resolve(new Response(JSON.stringify(body), { status }));

/** A Wednesday: the next weeks' points lead. */
const WEDNESDAY = new Date(2026, 9, 7, 10);

function draw(players: FreePlayerOut[], player: () => Promise<Response>) {
  vi.useFakeTimers({ now: WEDNESDAY, toFake: ["Date"] });
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    if (url.includes("/free")) return reply(200, answer(players));
    return url.includes("/players/") ? player() : reply(404, {});
  }) as LeagueFetch;
  const storage = {
    getItem: () => JSON.stringify({ leagueId: "1190000000000000500", username: "me" }),
    setItem: vi.fn(),
    removeItem: vi.fn(),
  };
  const drawn = render(
    <PlayerOpener
      platform="sleeper"
      serverUrl="https://s"
      storage={storage}
      fetch={fetch}
      token="t"
    >
      <FreePlayers
        fetch={fetch}
        serverUrl="https://s"
        token="t"
        platform="sleeper"
        leagueId="12"
        username="me"
      />
    </PlayerOpener>,
  );
  const reads = () => asked.filter((url) => url.includes("/players/")).length;
  return { ...drawn, reads };
}

const open = async (drawn: ReturnType<typeof draw>, name: string) => {
  const button = await waitFor(() =>
    drawn.getByRole("button", { name: new RegExp(`points over the next 4 weeks, ${name}`) }),
  );
  fireEvent.click(button);
  return button;
};
const opened = () => document.querySelector(".otl-slim-more")?.textContent ?? "";

describe("an opened free player", () => {
  it("is read only when opened, once, and shows his games and this week", async () => {
    const drawn = draw([row("Ann")], () => reply(200, view(4)));
    await waitFor(() => drawn.getByText("Ann"));
    expect(drawn.reads()).toBe(0);
    const button = await open(drawn, "Ann");
    await waitFor(() => expect(opened()).toContain("11.5 expected"));
    expect(opened()).toContain("Wouldn't improve your lineup over the next 4 weeks.");
    expect(opened()).toContain("This week: @ GB");
    expect(document.querySelectorAll(".ot-peek-games > span")).toHaveLength(3);
    expect(drawn.getByRole("button", { name: "Full player page" })).toBeTruthy();
    fireEvent.click(button);
    expect(opened()).toBe("");
    fireEvent.click(button);
    await waitFor(() => expect(opened()).toContain("11.5 expected"));
    expect(drawn.reads()).toBe(1);
  });

  it("names the game as the rows do, and says nothing of worth where no gain is given", async () => {
    const meets = { opponent: "DAL", home: false };
    const rows = [row("Bea", { gain: null, meets, kickoff: "2026-10-11T17:00:00Z" })];
    const drawn = draw(rows, () => reply(200, view(0)));
    await open(drawn, "Bea");
    await waitFor(() => expect(opened()).toContain("No games yet this season."));
    expect(opened()).toContain("This week: PIT, at DAL");
    expect(opened()).not.toContain("improve your lineup");
  });

  it("says why he can't simply be added", async () => {
    const drawn = draw([row("Cal", { gain: null, addable: "no" })], () => reply(200, view(1)));
    await open(drawn, "Cal");
    expect(opened().length).toBeGreaterThan(0);
    expect(document.querySelector(".otl-slim-more > p")).not.toBeNull();
  });

  it("keeps the rest when the read fails, and asks again on Try again", async () => {
    let status = 500;
    const drawn = draw([row("Dot")], () => reply(status, status === 200 ? view(2) : {}));
    await open(drawn, "Dot");
    await waitFor(() => expect(opened()).toContain("His games couldn't be read."));
    expect(opened()).toContain("Wouldn't improve");
    status = 200;
    fireEvent.click(drawn.getByRole("button", { name: "Try again" }));
    await waitFor(() => expect(opened()).toContain("11.5 expected"));
  });
});
