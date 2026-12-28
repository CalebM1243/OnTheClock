/** The player view: a row's picture opens it, on every League tab the same way. */
import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PlayerView } from "../src/core/api.gen";
import type { LeagueFetch } from "../src/league/load";
import { compareRows, pairWeeks } from "../src/player/compare-rows";
import { PlayerOpener, Tap } from "../src/player/Tap";

const HIM = { playerId: "77", name: "Ann Runner", position: "RB", team: "DET", injury: null };
const HER = { playerId: "88", name: "Bea Back", position: "RB", team: "GB", injury: null };

function view(player: typeof HIM, points: readonly (number | null)[], next: number): PlayerView {
  const played = points.filter((p): p is number => p !== null);
  const total = played.reduce((sum, p) => sum + p, 0);
  const week = points.length + 1;
  return {
    opponents: {},
    playerId: player.playerId,
    status: "yours",
    owner: "My Team",
    closed: null,
    restPoints: next + 1,
    restWeeks: 2,
    bodyPart: null,
    byeWeek: null,
    matchup: null,
    games: points.map((p, i) => ({ week: i + 1, points: p, bye: false })),
    season: {
      games: played.length,
      points: total,
      perGame: total / played.length,
      rank: Math.round(40 - total / 4),
      ranked: 80,
    },
    ahead: {
      week,
      player: {
        ...player,
        projected: next,
        perGame: next,
        counted: null,
        averaged: false,
        statusChanged: false,
        updatedAt: null,
      },
      status: "yours",
      inReserve: false,
      owner: "My Team",
      addable: null,
      weeks: [
        { week, points: next },
        { week: week + 1, points: next + 1 },
      ],
      thisWeekSource: "Sleeper's projection for this week",
      laterWeeksSource: "Sleeper's season projection per game",
      notes: [],
      projectionsAt: null,
    },
  };
}

const A = view(HIM, [20, 10, null, 6, 8, 30], 12);
const B = view(HER, [12, 12, 12, 12, 12, 12], 14.5);

afterEach(cleanup);

describe("two players' numbers side by side", () => {
  const rows = compareRows(A, B);
  const row = (label: string) => rows.find((one) => one.label === label);

  it("marks the larger number of each row, and nobody on a tie", () => {
    expect(row("This week")).toEqual({ label: "This week", a: "12.0", b: "14.5", lead: "b" });
    expect(row("Weeks 8–9")).toMatchObject({ a: "13.0", b: "15.5", lead: "b" });
    expect(row("A game this season")).toMatchObject({ a: "14.8", b: "12.0", lead: "a" });
    expect(row("Best game")).toMatchObject({ a: "30.0", b: "12.0", lead: "a" });
    expect(compareRows(A, A).every((one) => one.lead === null)).toBe(true);
  });

  it("averages the last four games he finished, not the weeks he missed", () => {
    expect(row("Last 4 games")).toMatchObject({ a: "13.5", b: "12.0", lead: "a" });
  });

  it("counts the lower rank as the better one, and games played", () => {
    expect(row("Rank this season")).toMatchObject({ a: "RB22", b: "RB22", lead: null });
    expect(row("Games played")).toMatchObject({ a: "5", b: "6", lead: "b" });
    const ahead = { ...B, season: { ...B.season!, rank: 3 } };
    expect(compareRows(A, ahead).find((one) => one.label === "Rank this season")).toMatchObject({
      b: "RB3",
      lead: "b",
    });
  });

  it("names no leader between ranks at different positions", () => {
    const receiver = {
      ...B,
      ahead: { ...B.ahead!, player: { ...B.ahead!.player, position: "WR" } },
    };
    const ranks = compareRows(A, { ...receiver, season: { ...B.season!, rank: 3 } });
    expect(ranks.find((one) => one.label === "Rank this season")).toMatchObject({
      a: "RB22",
      b: "WR3",
      lead: null,
    });
  });

  it("leaves a row out when neither has the number, and dashes the one who lacks it", () => {
    const bare: PlayerView = { ...B, season: null, restPoints: null, games: [] };
    const both = compareRows({ ...A, season: null, games: [] }, bare);
    expect(both.map((one) => one.label)).toEqual(["This week", "Weeks 8–9"]);
    expect(compareRows(A, bare).find((one) => one.label === "Best game")).toMatchObject({
      a: "30.0",
      b: "–",
      lead: null,
    });
  });

  it("says Bye for a bye week and what he has so far once his game is on", () => {
    const bye = { ...A, byeWeek: 7 };
    expect(compareRows(bye, B)[0]).toMatchObject({ a: "Bye", lead: "b" });
    const playing: PlayerView = {
      ...A,
      matchup: {
        opponent: "GB",
        home: true,
        kickoff: "2026-10-04T17:00:00Z",
        started: true,
        over: false,
        scored: 16.2,
        scoredAt: "2026-10-04T18:00:00Z",
      },
    };
    expect(compareRows(playing, B)[0]).toMatchObject({ a: "16.2 so far", lead: "a" });
  });

  it("pairs their weeks by number, with the most either scored", () => {
    const { weeks, top } = pairWeeks(A, { ...B, games: B.games.slice(0, 4) });
    expect(weeks.map((w) => w.week)).toEqual([1, 2, 3, 4, 5, 6, 7, 8]);
    expect(top).toBe(30);
    expect(weeks[4]).toMatchObject({ a: { points: 8 }, b: undefined });
  });
});

const store = {
  getItem: (key: string) =>
    key === "ontheclock.league.v1"
      ? JSON.stringify({ leagueId: "1190000000000000500", username: "me" })
      : null,
};

/** Answers by address: his view, a name looked up, the other's view. */
function server(found: (name: string) => { status: number; body: unknown }) {
  return vi.fn<LeagueFetch>((url) => {
    const at = new URL(url);
    const name = at.searchParams.get("name");
    const reply =
      name !== null ? found(name) : { status: 200, body: at.pathname.endsWith("/88") ? B : A };
    return Promise.resolve({ status: reply.status, json: () => Promise.resolve(reply.body) });
  });
}

const one = () => ({ status: 200, body: { player: B.ahead!.player, weeks: [], week: 7 } });

async function openCompare(fetch: LeagueFetch) {
  render(
    <PlayerOpener
      serverUrl="https://x.test"
      storage={store}
      fetch={fetch}
      token="k"
      platform="sleeper"
      view="week"
    >
      <Tap player={HIM} />
    </PlayerOpener>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Ann Runner, player details" }));
  const sheet = await screen.findByRole("dialog", { name: "Ann Runner" });
  fireEvent.click(
    await within(sheet).findByRole("button", { name: "Compare with another player" }),
  );
  const input = await within(sheet).findByLabelText("Compare Ann Runner with");
  const look = (name: string): void => {
    fireEvent.input(input, { target: { value: name } });
    fireEvent.click(within(sheet).getByRole("button", { name: "Look up" }));
  };
  return { sheet, look };
}

describe("Compare in the player view", () => {
  it("looks a name up in the same league and shows both side by side", async () => {
    const fetch = server(one);
    const { sheet, look } = await openCompare(fetch);
    look("  bea back ");
    const table = await within(sheet).findByRole("table", { name: "Ann Runner and Bea Back" });
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Ann Runner", expect.stringContaining("Bea Back")]);
    expect(within(table).getByRole("row", { name: /This week/ }).textContent).toContain("14.5");
    expect(sheet.textContent).toContain("Week 3: Ann Runner none, Bea Back 12.0.");
    const asked = fetch.mock.calls.map(([url]) => url);
    expect(asked.some((url) => url.includes("/player?user=me&name=bea%20back"))).toBe(true);
    expect(asked.some((url) => url.includes("/players/88?user=me"))).toBe(true);
  });

  it("goes back to his own view, and can start again with someone else", async () => {
    const { sheet, look } = await openCompare(server(one));
    look("Bea");
    await within(sheet).findByRole("table");
    fireEvent.click(within(sheet).getByRole("button", { name: "Compare with someone else" }));
    expect(within(sheet).queryByRole("table")).toBeNull();
    expect(within(sheet).getByLabelText("Compare Ann Runner with")).toBeTruthy();
    fireEvent.click(within(sheet).getByRole("button", { name: "Back to Ann Runner" }));
    expect(await within(sheet).findByText("Points each week")).toBeTruthy();
  });

  it("lists the players a name fits, and reads the one tapped", async () => {
    const choices = [
      { playerId: "88", name: "Bea Back", position: "RB", team: "GB" },
      { playerId: "89", name: "Bea Backer", position: "WR", team: null },
    ];
    const { sheet, look } = await openCompare(
      server(() => ({ status: 422, body: { detail: { choices } } })),
    );
    look("Bea");
    const list = await within(sheet).findByRole("list", { name: "Players that name fits" });
    // The one without a club is left out while another has one.
    expect(within(list).getAllByRole("button")).toHaveLength(1);
    fireEvent.click(within(list).getByRole("button", { name: /Bea Back/ }));
    expect(await within(sheet).findByRole("table")).toBeTruthy();
  });

  it("says so when nobody has that name, or it is the same player", async () => {
    const nobody = { status: 404, body: { detail: "No player in this league's numbers." } };
    const { sheet, look } = await openCompare(
      server((name) =>
        name === "Ann" ? { status: 200, body: { player: A.ahead!.player } } : nobody,
      ),
    );
    look("Zed");
    expect(await within(sheet).findByText(/No player by that name/)).toBeTruthy();
    look("Ann");
    expect(await within(sheet).findByText("That is the same player. Name another.")).toBeTruthy();
    expect(within(sheet).queryByRole("table")).toBeNull();
  });

  it("offers to try again when the server fails", async () => {
    let fails = true;
    const { sheet, look } = await openCompare(
      server(() => (fails ? { status: 500, body: {} } : one())),
    );
    look("Bea");
    const again = await within(sheet).findByRole("button", { name: /again/i });
    fails = false;
    fireEvent.click(again);
    expect(await within(sheet).findByRole("table")).toBeTruthy();
  });

  it.each([
    [false, "No points this season."],
    [true, "His games can't be read just now."],
  ])("offers no Compare for a player with no numbers at all (unread: %s)", async (unread, said) => {
    const bare: PlayerView = { ...A, ahead: null, season: null, games: [], gamesUnread: unread };
    render(
      <PlayerOpener
        serverUrl="https://x.test"
        storage={store}
        fetch={vi.fn<LeagueFetch>(() =>
          Promise.resolve({ status: 200, json: () => Promise.resolve(bare) }),
        )}
        token="k"
        platform="sleeper"
        view="week"
      >
        <Tap player={HIM} />
      </PlayerOpener>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Ann Runner, player details" }));
    const sheet = await screen.findByRole("dialog", { name: "Ann Runner" });
    await within(sheet).findByText(said);
    expect(within(sheet).queryByRole("button", { name: /Compare/ })).toBeNull();
  });
});
