/** A page under More of an ESPN league that drafted before ESPN opened week 1. */
import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { MorePage } from "../src/league/more-loader";
import type { TabProps } from "../src/league/types";

afterEach(cleanup);

const NOW = Date.parse("2027-08-29T14:00:00Z");
const HEADING = "Waiting for week 1";
const drafted = { leagueId: "77", season: 2027, drafted: true, readAgeSeconds: 3600 };
const played = {
  leagueId: "77",
  name: "Office Legends",
  season: 2027,
  readAt: "2027-08-29T13:00:00Z",
  teams: 12,
  slots: {},
  pictures: {},
  drafted: true,
  seasonOver: false,
  guillotine: false,
  leagueKind: null,
};

/** A server that answers the two lists, and `page` for everything else. */
function props(page: number, weekly: () => readonly unknown[] = () => []): TabProps {
  const kept = new Map([["ontheclock.league.espn.v1", "77"]]);
  return {
    serverUrl: "https://x.test",
    storage: {
      getItem: (key) => kept.get(key) ?? null,
      setItem: (key, value) => void kept.set(key, value),
    },
    fetch: (url) => {
      const [status, body] = url.endsWith("/practice/espn-leagues")
        ? [200, [drafted]]
        : url.endsWith("/api/v1/espn/leagues")
          ? [200, weekly()]
          : [page, {}];
      return Promise.resolve({ status, json: () => Promise.resolve(body) });
    },
    now: () => NOW,
    token: "league-token-0123456789",
    onKey: () => undefined,
    platform: "espn",
  };
}

const PAGES = ["standings", "power", "odds", "season-preview", "prizes", "hurt", "rules"];

describe("a drafted ESPN league waiting for week 1", () => {
  it.each(PAGES)("says when %s opens, and reports no fault", async (page) => {
    render(<MorePage {...props(404)} page={page} />);
    expect(await screen.findByRole("heading", { name: HEADING })).toBeTruthy();
    expect(screen.getByText(/This page starts with week 1/)).toBeTruthy();
    expect(screen.getByRole("link", { name: "Open my league on ESPN" })).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("still says so when the fault is ours", async () => {
    render(<MorePage {...props(500)} page="power" />);
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Error 500"));
    expect(screen.queryByRole("heading", { name: HEADING })).toBeNull();
  });

  it("leaves a league whose weeks are read as it was", async () => {
    render(<MorePage {...props(404, () => [played])} page="power" />);
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain("No season history yet"),
    );
  });
});
