import { describe, expect, it, vi } from "vitest";

import { loadSleeperState, readState } from "../src/league/draft-state";
import type { LeagueFetch } from "../src/league/load";

describe("the draft seat in the league's format answer", () => {
  it("is read as a whole seat from 1 to 64, else null", () => {
    const seat = (draftSlot: unknown) =>
      readState({ status: "pre_draft", draftId: "55", draftSlot })?.draftSlot;
    expect(seat(7)).toBe(7);
    expect(seat(64)).toBe(64);
    for (const odd of [0, -1, 65, 2.5, "7", null, undefined, {}]) expect(seat(odd)).toBeNull();
  });

  it("is null for a league that has drafted or is over", () => {
    expect(readState({ status: "in_season", draftSlot: 3 })?.draftSlot).toBeNull();
    expect(readState({ status: "complete", draftSlot: 3 })?.draftSlot).toBeNull();
    expect(
      readState({ status: "pre_draft", hasPlayers: true, draftSlot: 3 })?.draftSlot,
    ).toBeNull();
  });

  it("asks our server with the username in the request only when one is given", async () => {
    const urls: string[] = [];
    const fetchFn: LeagueFetch = (url) => {
      urls.push(url);
      return Promise.resolve({
        status: 200,
        json: () => Promise.resolve({ status: "pre_draft", draftId: "55", draftSlot: 2 }),
      });
    };
    const spy = vi.fn(fetchFn);
    const base = "https://draft.example";
    expect((await loadSleeperState(spy, base, "k", "118"))?.draftSlot).toBe(2);
    await loadSleeperState(spy, base, "k", "118", 1000, "me_user");
    await loadSleeperState(spy, base, "k", "118", 1000, "a b&c");
    expect(urls).toEqual([
      `${base}/api/v1/sleeper/leagues/118/format`,
      `${base}/api/v1/sleeper/leagues/118/format?user=me_user`,
      `${base}/api/v1/sleeper/leagues/118/format?user=a%20b%26c`,
    ]);
  });
});
