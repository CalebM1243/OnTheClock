import { beforeEach, describe, expect, it, vi } from "vitest";

import { forgetOwners, loadOwners, MOST_IDS, type OwnersOf } from "../src/site/owners";

const answer = (players: object, status = 200): Response =>
  new Response(JSON.stringify({ players, known: true, readAt: null }), { status });

function league(fetch: OwnersOf["fetch"], more: Partial<OwnersOf> = {}): OwnersOf {
  return {
    fetch,
    serverUrl: "https://example.test",
    token: "k",
    platform: "sleeper",
    leagueId: "1",
    user: "me",
    ...more,
  };
}

beforeEach(forgetOwners);

describe("loadOwners", () => {
  it("asks about the ids once each, with the username on Sleeper", async () => {
    const fetch = vi.fn((_url: string) =>
      Promise.resolve(answer({ a: { status: "yours", team: null } })),
    );
    const got = await loadOwners(league(fetch), ["b", "a", "b"]);
    expect(got.get("a")?.status).toBe("yours");
    expect(got.has("b")).toBe(false);
    expect(fetch.mock.calls[0]?.[0]).toBe(
      "https://example.test/api/v1/sleeper/leagues/1/owners?ids=a%2Cb&user=me",
    );
  });

  it("sends no username for ESPN and keeps an answer a minute", async () => {
    vi.useFakeTimers();
    const fetch = vi.fn((_url: string) => Promise.resolve(answer({})));
    const of = league(fetch, { platform: "espn" });
    await loadOwners(of, ["a"]);
    await loadOwners(of, ["a"]);
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(fetch.mock.calls[0]?.[0]).not.toContain("user=");
    vi.advanceTimersByTime(61_000);
    await loadOwners(of, ["a"]);
    expect(fetch).toHaveBeenCalledTimes(2);
    vi.useRealTimers();
  });

  it("asks in parts past the most the server takes", async () => {
    const fetch = vi.fn((_url: string) => Promise.resolve(answer({})));
    const ids = Array.from({ length: MOST_IDS + 1 }, (_, i) => String(i));
    await loadOwners(league(fetch), ids);
    expect(fetch).toHaveBeenCalledTimes(2);
    expect((await loadOwners(league(fetch), [])).size).toBe(0);
  });

  it("says nothing when the answer fails, and asks again", async () => {
    const fetch = vi
      .fn<OwnersOf["fetch"]>()
      .mockRejectedValueOnce(new Error("offline"))
      .mockResolvedValueOnce(answer({}, 503))
      .mockResolvedValue(answer({ a: { status: "free", team: null } }));
    expect((await loadOwners(league(fetch), ["a"])).size).toBe(0);
    expect((await loadOwners(league(fetch), ["a"])).size).toBe(0);
    expect((await loadOwners(league(fetch), ["a"])).size).toBe(1);
  });
});
