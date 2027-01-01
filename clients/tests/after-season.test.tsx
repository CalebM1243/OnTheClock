/** After the season, no tap ends on a closed or empty page (issue #2500). */
import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { saveChoice, savePlatform, type LeagueFetch } from "../src/league/load";
import { ClosedFind } from "../src/league/ClosedFind";
import { wishFind, takeFindWish } from "../src/league/find-wish";
import { MorePage, loadMorePage } from "../src/league/more-loader";
import { MoreList } from "../src/league/MoreList";
import { OFF_SEASON, SEASON_OVER } from "../src/league/off-season";
import { YourPlayers, type YourPlayersProps } from "../src/league/YourPlayers";
import { PlayerOpener } from "../src/player/Tap";

const LEAGUE = "1180208371531350016";
const NAMES = {
  players: [
    ["1", "Bijan Robinson", "RB", "ATL"],
    ["2", "Brian Robinson Jr.", "RB", "WAS"],
    ["3", "Allen Robinson", "WR", null],
  ],
};

const answer = (status: number, body: unknown) =>
  Promise.resolve({ status, json: () => Promise.resolve(body) });

function store(): {
  getItem: (key: string) => string | null;
  setItem: (k: string, v: string) => void;
} {
  const map = new Map<string, string>();
  return { getItem: (key) => map.get(key) ?? null, setItem: (k, v) => void map.set(k, v) };
}

function chosen() {
  const storage = store();
  saveChoice(storage, { leagueId: LEAGUE, username: "someone" });
  return storage;
}

const names: LeagueFetch = (url) =>
  url.includes("/nfl/players/names") ? answer(200, NAMES) : answer(404, { detail: "No." });

function look(name: string) {
  wishFind(name);
  const fetch = vi.fn(names);
  render(
    <PlayerOpener
      platform="sleeper"
      serverUrl="https://x.test"
      storage={chosen()}
      fetch={fetch}
      token="k"
    >
      <ClosedFind serverUrl="https://x.test" fetch={fetch} token="k" />
    </PlayerOpener>,
  );
  return fetch;
}

afterEach(async () => {
  // In act, so that a page's listeners are gone before the next name is asked for.
  await act(() => {
    cleanup();
    return Promise.resolve();
  });
  takeFindWish();
});

describe("a searched player in a finished Sleeper league", () => {
  it("shows nothing until a name is asked for", () => {
    render(<ClosedFind serverUrl="https://x.test" fetch={names} token="k" />);
    expect(screen.queryByRole("region")).toBeNull();
  });

  it("opens the one the name fits", async () => {
    const fetch = look("Bijan");
    expect(await screen.findByRole("dialog", { name: "Bijan Robinson" })).toBeTruthy();
    await waitFor(() =>
      expect(fetch.mock.calls.some(([url]) => url.includes("/players/1?"))).toBe(true),
    );
  });

  it("lists several of a name to choose from", async () => {
    look("Robinson");
    expect(await screen.findByText("3 players fit. Tap yours.")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Allen Robinson, player details" }));
    expect(await screen.findByRole("dialog", { name: "Allen Robinson" })).toBeTruthy();
  });

  it("says who nobody is by name", async () => {
    look("Zzyzx");
    expect(await screen.findByText("No player by the name “Zzyzx”.")).toBeTruthy();
  });
});

describe("a searched player in a finished ESPN league", () => {
  it("is asked for by his Sleeper id, for the server to match", async () => {
    wishFind("Bijan");
    const fetch = vi.fn(names);
    const storage = chosen();
    savePlatform(storage, "espn");
    storage.setItem("ontheclock.league.espn.v1", "252353");
    render(
      <PlayerOpener
        platform="espn"
        serverUrl="https://x.test"
        storage={storage}
        fetch={fetch}
        token="k"
      >
        <ClosedFind serverUrl="https://x.test" fetch={fetch} token="k" />
      </PlayerOpener>,
    );
    expect(await screen.findByRole("dialog", { name: "Bijan Robinson" })).toBeTruthy();
    await waitFor(() =>
      expect(
        fetch.mock.calls.some(([url]) =>
          url.includes("/espn/leagues/252353/players/1?from=sleeper"),
        ),
      ).toBe(true),
    );
  });
});

describe("Weeks ahead", () => {
  const more = (firstTab: string) =>
    render(
      <MoreList
        serverUrl="https://x.test"
        storage={chosen()}
        fetch={() => answer(404, {})}
        token="k"
        platform="sleeper"
        firstTab={firstTab}
        now={() => 0}
        onPick={() => undefined}
      />,
    );

  it("leaves More once the season is known to be over, and only then", async () => {
    more("This week");
    expect(await screen.findByRole("button", { name: "Weeks ahead" })).toBeTruthy();
    cleanup();
    more(OFF_SEASON);
    expect(await screen.findByRole("button", { name: "Standings" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Weeks ahead" })).toBeNull();
  });

  it("says so at an old link, with the way to Off-season and no Look again", async () => {
    await loadMorePage("weeks");
    const onOpenTab = vi.fn();
    const over = "This league's season ended after week 17. The pages under More still work.";
    for (const platform of ["sleeper", "espn"] as const) {
      const storage = chosen();
      storage.setItem("ontheclock.league.espn.v1", "252353");
      render(
        <MorePage
          page="weeks"
          serverUrl="https://x.test"
          storage={storage}
          fetch={() => answer(409, { detail: over })}
          token="k"
          platform={platform}
          now={() => 0}
          onOpenTab={onOpenTab}
          onKey={() => undefined}
        />,
      );
      expect(await screen.findByText(SEASON_OVER)).toBeTruthy();
      expect(screen.queryByRole("button", { name: "Look again" })).toBeNull();
      fireEvent.click(screen.getByRole("button", { name: `Go to ${OFF_SEASON}` }));
      expect(onOpenTab).toHaveBeenLastCalledWith("week");
      cleanup();
    }
  });
});

describe("Your players", () => {
  const props: YourPlayersProps = {
    serverUrl: "https://x.test",
    token: "k",
    fetch: () => answer(404, {}),
    storage: { getItem: () => null },
    now: () => 0,
    leagues: [],
    weekOf: () => null,
    read: () => undefined,
    onBack: vi.fn(),
  };

  it("says the seasons are over and leads back to Your leagues", () => {
    render(<YourPlayers {...props} ended />);
    expect(screen.getByRole("heading", { name: "Your seasons are over" })).toBeTruthy();
    expect(screen.queryByText(/Counted 0/)).toBeNull();
    fireEvent.click(screen.getAllByRole("button", { name: "Your leagues" }).at(-1)!);
    expect(props.onBack).toHaveBeenCalled();
  });
});
