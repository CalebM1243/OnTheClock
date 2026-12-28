/** Following a player: the star in his view, and "Players you follow" on Waivers. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { FollowedPlayer, PlayerView, WaiverPlayer } from "../src/core/api.gen";
import { Followed, inOrder, whereWords } from "../src/league/Followed";
import { forgetFollowed } from "../src/league/followed-load";
import type { LeagueFetch } from "../src/league/load";
import { KIND_KEY } from "../src/league/kind";
import { PlayerOpener, Tap } from "../src/player/Tap";

afterEach(() => {
  cleanup();
  forgetFollowed();
  vi.unstubAllGlobals();
});

const player = (name: string): WaiverPlayer => ({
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
});

const row = (name: string, over: Partial<FollowedPlayer> = {}): FollowedPlayer => ({
  player: player(name),
  listed: true,
  status: "free",
  owner: null,
  addable: "now",
  thisWeek: 9.4,
  ahead: 36,
  ...over,
});
const FREE = row("Ann Free");
const TAKEN = row("Bo Taken", { status: "taken", owner: "Sunday Crew", addable: null });
const GONE = row("Cy Gone", {
  listed: false,
  status: null,
  addable: null,
  thisWeek: null,
  ahead: null,
});

const list = (...players: FollowedPlayer[]) => ({
  week: 4,
  weeks: 4,
  players,
  projectionsAt: null,
});

interface Call {
  readonly method: string;
  readonly url: string;
}

/** A server that keeps a list; `save` is what a PUT or DELETE is answered with. With `lost`,
 * the list can't be read again once something is saved. */
function server(players: FollowedPlayer[], save = 204, view?: PlayerView, lost = false) {
  const calls: Call[] = [];
  let kept = players;
  const fetch: LeagueFetch = (url, init) => {
    const method = (init as { method?: string }).method ?? "GET";
    calls.push({ method, url: url.replace("https://s", "") });
    const said = (status: number, body: unknown) =>
      Promise.resolve({ ok: status < 300, status, json: () => Promise.resolve(body) });
    if (!url.includes("/followed")) return said(view === undefined ? 404 : 200, view ?? {});
    const saved = lost && calls.some((call) => call.method !== "GET");
    if (method === "GET") return saved ? said(503, {}) : said(200, list(...kept));
    if (save !== 204) return said(save, { detail: "At most 30 players in a league." });
    if (method === "PUT") kept = [...kept, row("Ann Runner")];
    else kept = kept.filter((one) => !url.includes(encodeURIComponent(one.player.playerId)));
    return said(204, null);
  };
  return { calls, fetch };
}

const card = (fetch: LeagueFetch) =>
  render(
    <Followed
      asking={{
        fetch,
        serverUrl: "https://s",
        token: "t",
        platform: "sleeper",
        leagueId: "12",
        username: "me",
      }}
    />,
  );

describe("where he is", () => {
  it("says it in one line", () => {
    expect(whereWords(FREE)).toBe("Free now");
    expect(whereWords(TAKEN)).toBe("On Sunday Crew");
    expect(whereWords(GONE)).toBe("Not listed now");
    expect(whereWords(row("x", { addable: "claim" }))).toBe("On waivers");
    expect(whereWords(row("x", { addable: "claim", claimRuns: "2099-10-07T08:00:00Z" }))).toMatch(
      /^On waivers until .*(AM|PM)$/,
    );
    expect(whereWords(row("x", { addable: "no" }))).toBe("Can't be added today");
  });
  it("puts those free now first, then on waivers, and keeps the order followed", () => {
    const other = row("Di Free");
    const claim = row("Ed Claim", { addable: "claim" });
    const rows = [TAKEN, claim, FREE, GONE, other];
    expect(inOrder(rows)).toEqual([FREE, other, claim, TAKEN, GONE]);
  });
});

describe("the card", () => {
  it("shows each kind of row and takes off one who isn't listed", async () => {
    const { calls, fetch } = server([TAKEN, FREE, GONE]);
    card(fetch);
    await screen.findByRole("heading", { name: "Players you follow" });
    const rows = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(rows[0]).toContain("Free now");
    expect(rows[1]).toContain("On Sunday Crew");
    expect(rows[2]).toContain("Not listed now");
    expect(calls[0]).toEqual({
      method: "GET",
      url: "/api/v1/sleeper/leagues/12/followed?user=me",
    });
    fireEvent.click(screen.getByRole("button", { name: "Unfollow Cy Gone" }));
    await waitFor(() => expect(screen.getAllByRole("listitem")).toHaveLength(2));
    expect(calls.at(-1)).toEqual({
      method: "DELETE",
      url: "/api/v1/sleeper/leagues/12/followed/Cy%20Gone?user=me",
    });
  });

  it("is not there when nobody is followed", async () => {
    const { calls, fetch } = server([]);
    const view = card(fetch);
    await waitFor(() => expect(calls).toHaveLength(1));
    expect(view.container.textContent).toBe("");
  });
});

const HIM = { playerId: "Ann Runner", name: "Ann Runner", position: "RB", team: "DET" };
const VIEW: PlayerView = {
  opponents: {},
  playerId: "Ann Runner",
  status: "taken",
  owner: "Punt Intended",
  closed: null,
  restPoints: null,
  restWeeks: 0,
  bodyPart: null,
  byeWeek: null,
  matchup: null,
  games: [],
  season: null,
  ahead: {
    week: 4,
    player: player("Ann Runner"),
    status: "taken",
    inReserve: false,
    owner: "Punt Intended",
    addable: null,
    weeks: [{ week: 4, points: 9.4 }],
    thisWeekSource: "Sleeper's projection",
    laterWeeksSource: "Sleeper's season projection",
    notes: [],
    projectionsAt: null,
  },
};

const ID = "1190000000000000500";
const LEAGUE = JSON.stringify({ leagueId: ID, username: "me" });

async function sheet(fetch: LeagueFetch, kept: Record<string, string> = {}) {
  const data: Record<string, string> = { "ontheclock.league.v1": LEAGUE, ...kept };
  render(
    <PlayerOpener
      serverUrl="https://s"
      storage={{ getItem: (key: string) => data[key] ?? null }}
      fetch={fetch}
      token="t"
      platform="sleeper"
      view="week"
      onOpenTab={() => undefined}
    >
      <Tap player={{ ...HIM, injury: null }} />
    </PlayerOpener>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Ann Runner, player details" }));
  await screen.findByRole("dialog");
}

describe("the star in his view", () => {
  it("follows and unfollows him", async () => {
    const { calls, fetch } = server([], 204, VIEW);
    await sheet(fetch);
    const star = await screen.findByRole("button", { name: "Follow" });
    expect(star.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(star);
    await waitFor(() => expect(calls.at(-1)?.method).toBe("GET"));
    const on = await screen.findByRole("button", { name: "Following" });
    expect(on.getAttribute("aria-pressed")).toBe("true");
    expect(calls.filter((call) => call.method === "PUT")).toHaveLength(1);
    fireEvent.click(on);
    await screen.findByRole("button", { name: "Follow" });
    expect(calls.at(-1)?.method).toBe("DELETE");
  });

  it("keeps him followed when the save lands and the list can't be read again", async () => {
    const { calls, fetch } = server([], 204, VIEW, true);
    await sheet(fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Follow" }));
    await waitFor(() => expect(calls.at(-1)?.method).toBe("GET"));
    const on = await screen.findByRole("button", { name: "Following" });
    await waitFor(() => expect(on.getAttribute("aria-pressed")).toBe("true"));
    expect(screen.queryByRole("alert")).toBeNull();
    // And the next press takes him off.
    fireEvent.click(on);
    await screen.findByRole("button", { name: "Follow" });
    expect(calls.at(-1)?.method).toBe("DELETE");
  });

  it("puts the star back and says why when a save fails", async () => {
    const { fetch } = server([], 409, VIEW);
    await sheet(fetch);
    fireEvent.click(await screen.findByRole("button", { name: "Follow" }));
    expect((await screen.findByRole("alert")).textContent).toBe("At most 30 players in a league.");
    expect(screen.getByRole("button", { name: "Follow" }).getAttribute("aria-pressed")).toBe(
      "false",
    );
  });

  it.each([
    ["a player of your own", { ...VIEW, status: "yours" as const }, {}],
    ["a best ball league", VIEW, { [KIND_KEY]: JSON.stringify({ [`sleeper:${ID}`]: "best" }) }],
  ])("is not there for %s", async (_, view, kept) => {
    const { calls, fetch } = server([], 204, view);
    await sheet(fetch, kept);
    await screen.findByText("This week");
    expect(screen.queryByRole("button", { name: /^Follow/ })).toBeNull();
    expect(calls.some((call) => call.url.includes("followed"))).toBe(false);
  });
});
