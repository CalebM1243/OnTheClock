/** A tapped draft reminder (#1648): the Draft page opens on the league it names. */
import { describe, expect, it, vi } from "vitest";

import { followDraftTap, TAP_WAIT_MS, type TappedPage } from "../src/dashboard/draft-tap";
import { ESPN_CHOICE_KEY, loadPlatform, savePlatform, type LeagueFetch } from "../src/league/load";

function memory(): { getItem(k: string): string | null; setItem(k: string, v: string): void } {
  const kept = new Map<string, string>();
  return { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => void kept.set(k, v) };
}

function page(hash: string): { page: TappedPage; addresses: string[] } {
  const addresses: string[] = [];
  return {
    addresses,
    page: {
      location: { hash, pathname: "/app/", search: "", origin: "https://s" },
      history: { state: null, replaceState: (_d, _u, url) => void addresses.push(url) },
    },
  };
}

const server = (status: number, body: unknown) => {
  const asked: string[] = [];
  const fetch = ((url: string) => {
    asked.push(url);
    return Promise.resolve({ ok: status === 200, status, json: () => Promise.resolve(body) });
  }) as unknown as LeagueFetch;
  return { fetch, asked };
};

const LEAGUE = { leagueId: "77", name: "Beta", season: 2027, readAt: "2027-08-01T00:00:00Z" };

describe("a tapped draft reminder", () => {
  it("chooses an ESPN league the extension sent", async () => {
    const store = memory();
    savePlatform(store, "sleeper");
    const at = page("#draft/espn/77");
    await followDraftTap(at.page, store, server(200, [LEAGUE]).fetch);
    expect(loadPlatform(store)).toBe("espn");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("77");
    expect(at.addresses).toEqual(["/app/"]);
  });

  it.each([
    [200, [{ ...LEAGUE, leagueId: "78" }]],
    [401, {}],
    [503, {}],
  ])("leaves the choice alone when the league isn't the person's (%i)", async (status, body) => {
    const store = memory();
    store.setItem(ESPN_CHOICE_KEY, "12");
    savePlatform(store, "sleeper");
    await followDraftTap(page("#draft/espn/77").page, store, server(status, body).fetch);
    expect(loadPlatform(store)).toBe("sleeper");
    expect(store.getItem(ESPN_CHOICE_KEY)).toBe("12");
  });

  it.each(["#draft", "#draft/espn/nonsense", "#draft/sleeper/1/jo"])(
    "asks nothing for %s",
    async (hash) => {
      const { fetch, asked } = server(200, [LEAGUE]);
      await followDraftTap(page(hash).page, memory(), fetch);
      expect(asked).toEqual([]);
    },
  );

  it("lets the page open when the server is slow", async () => {
    vi.useFakeTimers();
    try {
      const silent = ((_url: string, init?: { signal?: AbortSignal }) =>
        new Promise((_, reject) => {
          init?.signal?.addEventListener("abort", () => reject(new Error("aborted")));
        })) as unknown as LeagueFetch;
      const store = memory();
      savePlatform(store, "sleeper");
      let open = false;
      const tapped = followDraftTap(page("#draft/espn/77").page, store, silent).then(() => {
        open = true;
      });
      await vi.advanceTimersByTimeAsync(TAP_WAIT_MS + 100);
      expect(open).toBe(true);
      await tapped;
      expect(loadPlatform(store)).toBe("sleeper");
    } finally {
      vi.useRealTimers();
    }
  });
});
