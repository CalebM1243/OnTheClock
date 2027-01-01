// @vitest-environment happy-dom
/** Rankings and How long out mark your players, and Game weather reads your lineup, for a
 * person signed in by cookie: the key is empty (issue #2570). */
import { cleanup, render, renderHook, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { useStarters } from "../src/outlook/mine";
import { RankingsApp } from "../src/rankings/RankingsApp";
import { SIGNED_IN_NOTE } from "../src/site/signed-in-note";
import { TimeOutApp } from "../src/timeout/TimeOutApp";

afterEach(cleanup);

function store(who: "cookie" | "key" | "nobody") {
  const saved = new Map([
    ["ontheclock.league.v1", JSON.stringify({ leagueId: "1234567", username: "me" })],
  ]);
  if (who === "cookie") saved.set(SIGNED_IN_NOTE, "1");
  if (who === "key") saved.set("ontheclock.dashboard.v1", JSON.stringify({ token: "key" }));
  return {
    getItem: (k: string) => saved.get(k) ?? null,
    setItem: (k: string, v: string) => void saved.set(k, v),
    removeItem: (k: string) => void saved.delete(k),
  };
}

const mine = { playerId: "p1", name: "Test Back", position: "RB", team: "KC" };
const bodies = {
  "trade-league": {
    week: 4,
    weeksCounted: 14,
    teams: [{ teamId: "1", mine: true, label: "Mine", players: [mine] }],
  },
  rankings: {
    week: 4,
    weeks: 1,
    projectionsAt: null,
    closed: null,
    players: [
      {
        ...mine,
        rank: 1,
        injury: null,
        opponent: "DEN",
        home: true,
        kickoff: null,
        state: "upcoming",
        points: 12,
        scored: null,
        move: null,
      },
    ],
  },
  "time-out": {
    first: 2013,
    last: 2025,
    parts: [{ part: "knee", label: "Knee" }],
    part: "knee",
    position: "ALL",
    everyone: { cases: 9, back: null, again: null },
    offReserve: { cases: 9, back: null, again: null },
    onReserve: { cases: 9, back: null, again: null },
    hurt: [{ ...mine, injury: "Out", part: "knee" }],
  },
};

function server(asked: string[]) {
  return (url: string) => {
    asked.push(url);
    const found = Object.entries(bodies).find(([path]) => url.includes(path));
    return Promise.resolve({
      status: found === undefined ? 404 : 200,
      json: () => Promise.resolve(found?.[1] ?? {}),
    });
  };
}

const leagueReads = (asked: string[]) => asked.filter((url) => url.includes("/leagues/"));

describe.each(["cookie", "key"] as const)("signed in by %s", (who) => {
  const props = () => ({ serverUrl: "https://x.test", storage: store(who), fetch: server([]) });

  it("marks your player on Rankings", async () => {
    render(<RankingsApp {...props()} />);
    expect(await screen.findByText("Yours")).toBeTruthy();
  });

  it("lists your hurt player on How long out", async () => {
    render(<TimeOutApp {...props()} />);
    expect(await screen.findByText("Your hurt players")).toBeTruthy();
  });

  it("reads your lineup for Game weather", async () => {
    const asked: string[] = [];
    const storage = store(who);
    const token = who === "key" ? "key" : "";
    renderHook(() => useStarters(server(asked), "https://x.test", token, storage, 4));
    await waitFor(() => expect(leagueReads(asked)).toHaveLength(1));
  });
});

it("reads no league for a stranger", async () => {
  const asked: string[] = [];
  const storage = store("nobody");
  const props = { serverUrl: "https://x.test", storage, fetch: server(asked) };
  render(<RankingsApp {...props} />);
  render(<TimeOutApp {...props} />);
  renderHook(() => useStarters(props.fetch, props.serverUrl, "", storage, 4));
  await screen.findByText("Test Back");
  expect(leagueReads(asked)).toEqual([]);
});
