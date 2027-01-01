/** A finished ESPN league known only by its kept history says nothing of how it was played:
 * what the device was told during the season stands. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { KIND_KEY, useGuillotine } from "../src/league/kind";

afterEach(cleanup);

function store(items: Record<string, string> = {}) {
  const map = new Map(Object.entries(items));
  return {
    getItem: (key: string) => map.get(key) ?? null,
    setItem: (key: string, value: string) => void map.set(key, value),
    removeItem: (key: string) => void map.delete(key),
  };
}

function shows(storage: ReturnType<typeof store>, league: Record<string, unknown>) {
  const fetch = () =>
    Promise.resolve(
      new Response(JSON.stringify([{ leagueId: "7", season: 2026, ...league }]), { status: 200 }),
    );
  function Probe() {
    const found = useGuillotine({
      serverUrl: "",
      storage,
      fetch,
      token: "t".repeat(8),
      platform: "espn",
    });
    return <p>{String(found)}</p>;
  }
  render(<Probe />);
}

const kept = { readAt: "2027-01-03T12:00:00Z" };

describe("a guillotine league after its weekly read is gone", () => {
  it("stays one", async () => {
    const storage = store({ [KIND_KEY]: JSON.stringify({ "espn:7": true }) });
    storage.setItem("ontheclock.league.espn.v1", "7");
    shows(storage, { ...kept, seasonOver: true });
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.getByRole("paragraph").textContent).toBe("true");
  });

  it("stays one when the site no longer lists it", async () => {
    const storage = store({ [KIND_KEY]: JSON.stringify({ "espn:8": true }) });
    storage.setItem("ontheclock.league.espn.v1", "8");
    // Another league is all that is listed: its answer is not this one's.
    shows(storage, { ...kept, seasonOver: false, guillotine: false });
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.getByRole("paragraph").textContent).toBe("true");
  });

  it("is told apart while the server still says", async () => {
    const storage = store({ [KIND_KEY]: JSON.stringify({ "espn:7": true }) });
    shows(storage, { ...kept, seasonOver: false, guillotine: false });
    await screen.findByText("false");
  });
});
