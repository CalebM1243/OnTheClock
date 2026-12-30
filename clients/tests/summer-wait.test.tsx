/** A finished league asks for nothing before June (#3175). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { rememberOver } from "../src/league/over-leagues";
import { LeagueBar } from "../src/site/LeagueBar";
import { DEFAULT_SETUP, saveSetup, type LeagueSetup } from "../src/site/league-setup";
import { SavedListLater } from "../src/site/SavedListLater";
import { OPENS_IN_SUMMER, waitsForSummer } from "../src/site/summer-wait";

const LEAGUE = "1180208371531350016";
const setup: LeagueSetup = {
  ...DEFAULT_SETUP,
  settingsRead: false,
  source: { kind: "sleeper", id: LEAGUE, name: "L" },
};

function store(over: boolean) {
  const map = new Map<string, string>();
  const storage = {
    getItem: (k: string) => map.get(k) ?? null,
    setItem: (k: string, v: string) => void map.set(k, v),
    removeItem: (k: string) => void map.delete(k),
  };
  if (over) rememberOver({ storage, platform: "sleeper" }, LEAGUE);
  return storage;
}

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

const at = (day: string): number => Date.parse(`${day}T18:00:00Z`);

describe("waitsForSummer", () => {
  it("runs from the season's end until 1 June, for a league known to be over", () => {
    const kept = store(true);
    for (const day of ["2026-12-29", "2027-01-04", "2027-02-15", "2027-05-31"])
      expect(waitsForSummer(setup, kept, at(day)), day).toBe(true);
    for (const day of ["2027-06-01", "2027-08-20", "2027-09-12"])
      expect(waitsForSummer(setup, kept, at(day)), day).toBe(false);
    expect(waitsForSummer(setup, store(false), at("2027-01-04"))).toBe(false);
    expect(waitsForSummer(DEFAULT_SETUP, kept, at("2027-01-04"))).toBe(false);
  });
});

describe("Prep's league row", () => {
  function bar(over: boolean, read = false): string {
    vi.useFakeTimers({ now: at("2027-01-04"), toFake: ["Date"] });
    const view = render(
      <LeagueBar
        setup={{ ...setup, settingsRead: read }}
        onChange={() => undefined}
        storage={store(over)}
        serverUrl="https://x.test"
        token=""
        fetch={() => Promise.resolve({ status: 404, json: () => Promise.resolve({}) })}
      />,
    );
    return view.container.textContent ?? "";
  }

  it("says when the new season opens, in place of what isn't read or done", () => {
    const said = bar(true);
    expect(said).toContain(OPENS_IN_SUMMER);
    expect(said).not.toMatch(/not read yet|to do/);
    expect(screen.getByRole("button", { name: "Change" })).toBeTruthy();
  });

  it("keeps settings that were read, for a practice draft in winter", () => {
    const said = bar(true, true);
    expect(said).toContain("10 teams");
    expect(said).toContain(OPENS_IN_SUMMER);
    expect(said).not.toContain("to do");
  });

  it("still asks where nobody has said that the season is over", () => {
    const said = bar(false);
    expect(said).toContain("Settings not read yet");
    expect(said).toContain("to do");
    expect(said).not.toContain(OPENS_IN_SUMMER);
  });

  it("the Draft page's list says the same", async () => {
    vi.useFakeTimers({ now: at("2027-01-04"), toFake: ["Date"] });
    const kept = store(true);
    saveSetup(kept, setup);
    render(<SavedListLater storage={kept} />);
    expect(await screen.findByText(OPENS_IN_SUMMER)).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Get ready|to do/ })).toBeNull();
  });
});
