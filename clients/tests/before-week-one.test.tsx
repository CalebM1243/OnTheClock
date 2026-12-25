/** A league with no week played: every page under More says it starts with week 1, with a
 * way to the first tab and no red error. A real failure still is one (issue #1403). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { ComponentChildren, JSX } from "preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DraftVsReality } from "../src/league/DraftVsReality";
import { PlayoffOdds } from "../src/league/PlayoffOdds";
import { PowerRankings } from "../src/league/PowerRankings";
import { Rivalries } from "../src/league/Rivalries";
import { Transactions } from "../src/league/Transactions";
import { loadDraftReport } from "../src/league/draft-load";
import { loadRivalries, loadTransactions, type LeagueFetch } from "../src/league/load";
import { MoreHome } from "../src/league/more-home";
import { loadPlayoffOdds } from "../src/league/oddsLoad";
import { loadPower } from "../src/league/power-load";
import { beforeWeekOne } from "../src/league/season-over";

afterEach(cleanup);

const SERVER = "https://ontheclock.example";
const TOKEN = "league-token-0123456789";
const LEAGUE = "11111111";
const store = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };

const server =
  (status: number, body: unknown = {}): LeagueFetch =>
  () =>
    Promise.resolve({ status, json: () => Promise.resolve(body) });

/** What the Sleeper routes of each page say before anything is played. */
const SAID = {
  week: "no week has been played yet",
  regular: "no regular-season week has been played yet",
  game: "no game of this league has been played yet",
};

const base = (fetch: LeagueFetch) => ({
  serverUrl: SERVER,
  fetch,
  token: TOKEN,
  platform: "sleeper" as const,
  leagueId: LEAGUE,
});

type Page = readonly [string, string, (fetch: LeagueFetch) => JSX.Element, string];

const moves = (
  as: "moves" | "managers" | "recap" | "whatif" | "regret" | "luck",
  word: string,
): Page => [
  as,
  SAID.week,
  (fetch) => <Transactions {...base(fetch)} onKey={() => undefined} as={as} />,
  word,
];

const PAGES: readonly Page[] = [
  moves("moves", "trades"),
  moves("managers", "manager"),
  moves("recap", "awards"),
  moves("whatif", "standings"),
  moves("regret", "bench"),
  moves("luck", "schedule"),
  ["power", SAID.week, (fetch) => <PowerRankings {...base(fetch)} />, "rank"],
  [
    "odds",
    SAID.regular,
    (fetch) => <PlayoffOdds {...base(fetch)} username="" storage={store} />,
    "playoff",
  ],
  ["rivalries", SAID.game, (fetch) => <Rivalries {...base(fetch)} storage={store} />, "record"],
  [
    "draft",
    SAID.week,
    (fetch) => <DraftVsReality {...base(fetch)} onKey={() => undefined} />,
    "draft",
  ],
];

function Home(props: {
  readonly first?: string;
  readonly open?: (id: string) => void;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <MoreHome.Provider
      value={{
        now: () => 0,
        storage: { getItem: () => null, setItem: () => undefined },
        token: "league-token-0123456789",
        platform: "sleeper",
        firstTab: props.first ?? "This week",
        onOpenTab: props.open ?? (() => undefined),
      }}
    >
      {props.children}
    </MoreHome.Provider>
  );
}

describe("each page before week 1", () => {
  it.each(PAGES)("%s says when it starts and nothing is wrong", async (_n, said, page, word) => {
    const open = vi.fn();
    render(<Home open={open}>{page(server(409, { detail: said }))}</Home>);
    expect(await screen.findByRole("heading", { name: "Starts with week 1" })).toBeTruthy();
    expect(document.querySelector(".ots-empty p")?.textContent).toContain(word);
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.queryByText("Try again")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Go to This week" }));
    expect(open).toHaveBeenCalledWith("week");
  });

  it.each(PAGES)("%s still shows a real failure with Try again", async (_n, _s, page) => {
    render(<Home>{page(server(503))}</Home>);
    await waitFor(() => expect(screen.getByRole("alert")).toBeTruthy());
    expect(screen.getByRole("button", { name: "Try again" })).toBeTruthy();
    expect(screen.queryByText("Starts with week 1")).toBeNull();
  });
});

describe("the way back", () => {
  const power = () => <PowerRankings {...base(server(409, { detail: SAID.week }))} />;

  it("is called what the first tab is called now", async () => {
    render(<Home first="Your draft">{power()}</Home>);
    expect(await screen.findByRole("button", { name: "Go to Your draft" })).toBeTruthy();
  });

  it("is left out where there is nowhere to go", async () => {
    render(power());
    expect(await screen.findByText("Starts with week 1")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("names a later first week where the league has one", async () => {
    const later = server(409, { detail: "This page starts once week 3 has been played." });
    render(<PowerRankings {...base(later)} platform="espn" />);
    expect(await screen.findByText("Starts with week 3")).toBeTruthy();
  });
});

describe("the loaders", () => {
  const waiting = (message: string) => ({ kind: "stale", message, waiting: true });

  it("turn every nothing-played 409 into a calm answer", async () => {
    const at = (detail: string) => server(409, { detail });
    const week = "No week of this league has been played yet.";
    expect(await loadPower(at(SAID.week), SERVER, TOKEN, "sleeper", LEAGUE)).toEqual(waiting(week));
    expect(await loadTransactions(at(SAID.week), SERVER, TOKEN, "sleeper", LEAGUE)).toEqual(
      waiting(week),
    );
    expect(await loadRivalries(at(SAID.game), SERVER, TOKEN, "sleeper", LEAGUE)).toEqual(
      waiting("No game of this league has been played yet."),
    );
    expect((await loadDraftReport(at(SAID.week), SERVER, TOKEN, "sleeper", LEAGUE)).kind).toBe(
      "stale",
    );
    const ask = { platform: "sleeper" as const, leagueId: LEAGUE, username: "" };
    expect((await loadPlayoffOdds(at(SAID.regular), SERVER, TOKEN, ask)).kind).toBe("stale");
  });

  it.each([
    "week 3 has no recap: it is not finished, or nothing was scored in it",
    "This league has no finished draft to grade.",
    "rosters are not a list",
  ])("do not take %s for nothing played", (detail) => {
    expect(beforeWeekOne({ detail }, "x")).toBeNull();
  });
});
