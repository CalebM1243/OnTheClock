/** "Compare two of your players" on the Lineup tab (#1605). */
import { render } from "preact";
import { act } from "preact/test-utils";
import { afterEach, describe, expect, it } from "vitest";

import type { LineupOut, LineupPlayerOut, MatchupOut } from "../src/core/api.gen";
import { CompareAny, tapped } from "../src/league/CompareAny";
import { compareTwo } from "../src/league/compare";

const man = (name: string, change: Partial<LineupPlayerOut> = {}): LineupPlayerOut => ({
  playerId: name,
  name,
  position: "WR",
  team: "KC",
  projected: 12,
  counted: null,
  injury: null,
  low: 4,
  high: 21,
  kickoff: "2026-12-27T18:00:00Z",
  ...change,
});

const options = { time: () => "Sun 12:00 PM" };
const best = new Set(["Ann", "Cal"]);
const verdict = (...names: string[]): string =>
  compareTwo(
    names.map((n) => man(n)),
    best,
    options,
  ).verdict;

describe("the closing line", () => {
  it("says which the best lineup starts, in either order", () => {
    expect(verdict("Ann", "Bo")).toBe("Our best lineup starts Ann.");
    expect(verdict("Bo", "Ann")).toBe("Our best lineup starts Ann.");
    expect(verdict("Ann", "Cal")).toBe("Our best lineup starts both.");
    expect(verdict("Bo", "Di")).toBe("Our best lineup starts neither.");
  });

  it("is left out once a game has started", () => {
    const two = [man("Ann", { locked: true }), man("Bo")];
    const found = compareTwo(two, best, options);
    expect(found.verdict).toBe("");
    expect(found.rows.find((r) => r.label === "Kickoff")?.values[0]).toBe("Sun 12:00 PM, locked");
  });

  it("keeps the last two tapped, and lets one go", () => {
    expect(tapped(["a", "b"], "c")).toEqual(["b", "c"]);
    expect(tapped(["a", "b"], "a")).toEqual(["b"]);
  });
});

const lineup = (change: Partial<LineupOut> = {}): LineupOut =>
  ({
    week: 16,
    opponent: "Them",
    best: [{ slot: "WR", player: man("Ann") }],
    ...change,
  }) as LineupOut;

const both: MatchupOut = {
  week: 16,
  current: true,
  seats: [{ slot: "WR", mine: man("Bo"), theirs: null }],
  mine: {
    name: "Me",
    teamId: "1",
    projected: 12,
    scored: null,
    shown: "set",
    bench: [man("Ann"), man("Cal", { injury: "Out", projected: 0 })],
  },
  theirs: {
    name: "Them",
    teamId: "2",
    projected: 12,
    scored: null,
    shown: "set",
    bench: [],
  },
};

const host = document.createElement("div");
afterEach(() => render(null, host));

async function settle(): Promise<void> {
  for (let i = 0; i < 5; i++) await act(() => new Promise((done) => setTimeout(done, 0)));
}

function draw(
  answers: (() => Response | Promise<Response>)[],
  out = lineup(),
): { asked: () => number } {
  let asked = 0;
  render(
    <CompareAny
      serverUrl="http://server"
      fetch={() => Promise.resolve((answers[asked++] ?? answers[0]!)())}
      token="t"
      platform="sleeper"
      leagueId="1"
      username="me"
      lineup={out}
      now={Date.parse("2026-12-25T00:00:00Z")}
    />,
    host,
  );
  return { asked: () => asked };
}

const open = async (): Promise<void> => {
  const fold = host.querySelector("details")!;
  await act(() => {
    fold.open = true;
    fold.dispatchEvent(new Event("toggle"));
  });
  await settle();
};

const tap = async (name: string): Promise<void> => {
  const button = [...host.querySelectorAll("button")].find((b) => b.textContent?.startsWith(name));
  await act(() => button?.click());
};

const ok = (): Response => new Response(JSON.stringify(both));

describe("the fold", () => {
  it("reads the team once, when first opened, and compares two taps", async () => {
    const read = draw([ok]);
    expect(read.asked()).toBe(0);
    await open();
    expect(host.textContent).toContain("Tap two players.");
    await tap("Bo");
    await tap("Ann");
    expect(host.querySelector('[aria-live="polite"] table')).not.toBeNull();
    expect(host.textContent).toContain("Our best lineup starts Ann.");
    expect(host.querySelectorAll('[aria-pressed="true"]')).toHaveLength(2);
    await tap("Cal");
    expect([...host.querySelectorAll("thead th")].map((th) => th.textContent)).toEqual([
      "Ann",
      "Cal",
    ]);
    await open();
    expect(read.asked()).toBe(1);
  });

  it("says it is reading until the players are in", async () => {
    let answer = (_: Response): void => undefined;
    draw([() => new Promise<Response>((done) => (answer = done))]);
    await open();
    expect(host.textContent).toContain("Reading your players…");
    answer(ok());
    await settle();
    expect(host.textContent).not.toContain("Reading your players…");
    expect(host.textContent).toContain("Tap two players.");
  });

  it("offers another try after a failed read", async () => {
    const read = draw([() => new Response("{}", { status: 500 }), ok]);
    await open();
    expect(host.textContent).toContain("We couldn't load your players");
    await tap("Try again");
    await settle();
    expect(read.asked()).toBe(2);
    expect(host.textContent).toContain("Tap two players.");
  });

  it.each([
    ["on a bye", { opponent: null }],
    ["with nothing to set", { best: [] }],
  ])("is not there %s", (_, change) => {
    draw([ok], lineup(change));
    expect(host.textContent).toBe("");
  });
});
