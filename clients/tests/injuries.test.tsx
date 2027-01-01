import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { InjuredPlayer, Injuries } from "../src/core/api.gen";
import { InjuriesApp } from "../src/injuries/InjuriesApp";
import { loadInjuries } from "../src/injuries/load";
import { DEFAULT_SETUP, saveSetup } from "../src/site/league-setup";
import { forgetAccountProbe } from "../src/site/account-probe";
import {
  dayWord,
  FIRST_IN_SEPTEMBER,
  missedLatest,
  notYet,
  playerKey,
  yourRows,
} from "../src/injuries/words";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const man = (name: string, more: Partial<InjuredPlayer> = {}): InjuredPlayer => ({
  playerId: name,
  name,
  team: "KC",
  position: "RB",
  injury: "Knee",
  practice: ["none", "limited", "later"],
  status: "",
  tag: null,
  tagAt: null,
  sleeperId: null,
  ...more,
});

const report = (players: InjuredPlayer[], more: Partial<Injuries> = {}): Injuries => ({
  season: 2026,
  week: 17,
  published: "2027-01-01T07:01:00Z",
  games: [
    {
      away: "DEN",
      home: "KC",
      kickoff: "2027-01-03T18:00:00Z",
      days: ["2026-12-30", "2026-12-31", "2027-01-01"],
      players,
    },
    { away: "BUF", home: "MIA", kickoff: "2027-01-03T21:00:00Z", days: [], players: [] },
  ],
  ...more,
});

describe("words", () => {
  it("names the day of a date as written, whatever the reader's time zone", () => {
    expect(dayWord("2026-12-30")).toBe("Wed");
    expect(dayWord("")).toBe("");
  });

  it("counts only the newest day anything is known of", () => {
    expect(missedLatest(man("a", { practice: ["full", "none", "later"] }))).toBe(true);
    expect(missedLatest(man("a", { practice: ["none", "full", "unknown"] }))).toBe(false);
    expect(missedLatest(man("a", { practice: ["resting", "later", "later"] }))).toBe(false);
    expect(missedLatest(man("a", { practice: ["later", "later", "later"] }))).toBe(false);
  });

  it("says September out of season, else that the week's report isn't in", () => {
    expect(notYet(1, Date.parse("2027-05-10T12:00:00Z"))).toBe(FIRST_IN_SEPTEMBER);
    expect(notYet(2, Date.parse("2027-09-15T12:00:00Z"))).toContain("week 2");
  });

  it("finds your players by name and club", () => {
    const mine = new Set([playerKey("Sam Jones Jr.", "KC")]);
    const all = { position: "All", missed: false } as const;
    const { games } = report([man("Sam Jones"), man("Al Poe")]);
    expect(yourRows(games, mine, all).map((r) => r.player.name)).toEqual(["Sam Jones"]);
    expect(yourRows(games, mine, { ...all, position: "WR" })).toEqual([]);
    expect(playerKey("Al Poe", "WSH")).toBe(playerKey("Al Poe", "WAS"));
  });
});

const answer = (body: unknown, status = 200) =>
  (() => Promise.resolve(new Response(JSON.stringify(body), { status }))) as never;

function memory(token = "k".repeat(24)) {
  const kept = new Map([
    ["ontheclock.dashboard.v1", JSON.stringify({ token, draftId: null, slots: {} })],
  ]);
  return {
    getItem: (k: string) => kept.get(k) ?? null,
    setItem: (k: string, v: string) => void kept.set(k, v),
  };
}

const show = (body: Injuries, status = 200) =>
  render(
    <InjuriesApp
      serverUrl="https://x"
      storage={memory()}
      fetch={answer(body, status)}
      now={() => Date.parse("2026-12-31T12:00:00Z")}
    />,
  );

describe("the page", () => {
  it("shows each day in words, the game status and Sleeper's newer tag", async () => {
    show(
      report([
        man("Sam Jones", { status: "Questionable", tag: "Out", tagAt: "2027-01-02T20:00:00Z" }),
      ]),
    );
    await screen.findByRole("heading", { name: /DEN.* at KC/ });
    const days = within(screen.getByRole("list", { name: "Practice" })).getAllByRole("listitem");
    expect(days.map((d) => d.textContent)).toEqual([
      "Wed ○ No practice",
      "Thu ◐ Limited",
      "Fri · Not in yet",
    ]);
    expect(screen.getByText("Questionable")).toBeTruthy();
    expect(screen.getByText("Out")).toBeTruthy();
    expect(screen.getByText(/CC BY 4.0/)).toBeTruthy();
    // His letters and club logo, never another site's face for nflverse's number.
    const pictures = [...document.querySelectorAll(".oti-man img")].map((i) =>
      i.getAttribute("src"),
    );
    expect(document.querySelector(".oti-man .op-pic")).not.toBeNull();
    expect(pictures.every((src) => src?.includes("teamlogos"))).toBe(true);
    // A game with nobody listed is not drawn.
    expect(screen.queryByRole("heading", { name: /BUF.* at MIA/ })).toBeNull();
  });

  it("opens a man Sleeper's list holds from his face, and leaves the others as they were", async () => {
    show(report([man("Sam Jones", { sleeperId: "421" }), man("Al Poe")]));
    const face = await screen.findByRole("button", { name: "Sam Jones, player details" });
    expect(face.getAttribute("data-player")).toBe("421");
    expect(face.querySelector(".op-pic")).not.toBeNull();
    expect(screen.getAllByRole("button", { name: /player details/ })).toHaveLength(1);
  });

  it("filters by position and by the latest practice", async () => {
    show(
      report([
        man("Sam Jones", { practice: ["full", "none", "later"] }),
        man("Al Poe", { position: "WR", practice: ["full", "full", "later"] }),
      ]),
    );
    await screen.findByText("Al Poe");
    fireEvent.click(screen.getByRole("checkbox", { name: "Missed the latest practice" }));
    expect(screen.queryByText("Al Poe")).toBeNull();
    expect(screen.getByText("Sam Jones")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "WR" }));
    expect(screen.getByText("Nobody on the report matches.")).toBeTruthy();
  });

  it("says when the week has no report yet, and when the season is over", async () => {
    show(report([], { published: null }));
    expect(await screen.findByText("The first report for week 17 isn't in yet.")).toBeTruthy();
    cleanup();
    show(report([], { week: null, games: [] }));
    expect(await screen.findByText("The regular season is over.")).toBeTruthy();
  });

  it("says so when the report can't be had, and offers another try", async () => {
    show(report([]), 500);
    await waitFor(() => expect(screen.getByRole("button", { name: /again/i })).toBeTruthy());
    const bad = await loadInjuries(answer({}), "https://x", "k".repeat(24));
    expect(bad.kind).toBe("problem");
  });
});

describe("your players", () => {
  it("are listed first for the usual sign-in, which has no key", async () => {
    forgetAccountProbe();
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response(JSON.stringify({ google: true, signedIn: true }))),
    );
    const storage = memory("");
    const source = { kind: "sleeper", id: "123456789012" } as const;
    saveSetup(storage, { ...DEFAULT_SETUP, source });
    const player = { playerId: "1", name: "Sam Jones", position: "RB", team: "KC" };
    const team = { teamId: "1", label: "Me", mine: true, players: [player] };
    const league = { week: 17, weeksCounted: 16, teams: [team] };
    const fetch = ((url: string) =>
      Promise.resolve(
        new Response(
          JSON.stringify(
            url.includes("trade-league") ? league : report([man("Sam Jones"), man("Al Poe")]),
          ),
        ),
      )) as never;
    render(<InjuriesApp serverUrl="https://x" storage={storage} fetch={fetch} />);
    const yours = await screen.findByRole("region", { name: "Your players" });
    expect(within(yours).getByText("Sam Jones")).toBeTruthy();
    expect(within(yours).queryByText("Al Poe")).toBeNull();
  });

  it("waits for your roster before drawing the week, so nothing moves", async () => {
    forgetAccountProbe();
    vi.stubGlobal("fetch", () =>
      Promise.resolve(new Response(JSON.stringify({ google: true, signedIn: true }))),
    );
    const storage = memory("");
    const source = { kind: "sleeper", id: "123456789012" } as const;
    saveSetup(storage, { ...DEFAULT_SETUP, source });
    let lose = (): void => undefined;
    const roster = new Promise<Response>((resolve) => {
      lose = () => resolve(new Response("{}", { status: 500 }));
    });
    const asked: string[] = [];
    const fetch = ((url: string) => {
      asked.push(url);
      return url.includes("trade-league")
        ? roster
        : Promise.resolve(new Response(JSON.stringify(report([man("Sam Jones")]))));
    }) as never;
    render(<InjuriesApp serverUrl="https://x" storage={storage} fetch={fetch} />);
    await waitFor(() => expect(asked.some((url) => url.includes("/injuries"))).toBe(true));
    expect(screen.queryByText("Sam Jones")).toBeNull();
    lose();
    // A roster that can't be read doesn't keep the report back.
    expect(await screen.findByText("Sam Jones")).toBeTruthy();
  });
});
