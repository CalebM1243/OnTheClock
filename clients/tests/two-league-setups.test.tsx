import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { forgetYahoo } from "../src/account/forget-yahoo";
import { chooseLeague, followLink, loadSetupWithLeague } from "../src/site/league-link";
import { loadSetup, saveSetup, type LeagueSetup, type Source } from "../src/site/league-setup";
import { LeagueSwitch } from "../src/site/LeagueSwitch";
import { switchEntries } from "../src/site/switch-entries";
import { keptSetups, MAX_SETUPS, SETUPS_KEY } from "../src/site/setups";

class Store {
  readonly map = new Map<string, string>();
  getItem(key: string): string | null {
    return this.map.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.map.set(key, value);
  }
  removeItem(key: string): void {
    this.map.delete(key);
  }
}

const ESPN: Source = { kind: "espn", id: "123456", name: "Paper Lanterns" };
const SLEEPER: Source = { kind: "sleeper", id: "900000000000000001", name: "Gravy Boat" };
const EXTRAS = "ontheclock.keepers.extras.v1";

/** A browser with only the old single record, on ESPN, and the Sleeper username. */
function old(): Store {
  const store = new Store();
  store.setItem(
    "ontheclock.setup.v1",
    JSON.stringify({ source: ESPN, teams: 10, slot: 7, platform: "espn" }),
  );
  store.setItem(
    "ontheclock.league.v1",
    JSON.stringify({ leagueId: "900000000000000001", username: "someone", name: "Gravy Boat" }),
  );
  return store;
}

const edit = (store: Store, patch: Partial<LeagueSetup>): void =>
  saveSetup(store, { ...loadSetup(store), ...patch });

afterEach(cleanup);

describe("a preparation for each league", () => {
  it("moves the old record to its league, and going over and back keeps spot and keepers", () => {
    const store = old();
    store.setItem(EXTRAS, '{"maxKeepers":2}');
    const first = chooseLeague(store, SLEEPER);
    expect(first).toMatchObject({ source: SLEEPER, slot: 0, settingsRead: false });
    expect(store.getItem(EXTRAS)).toBe("{}");
    edit(store, { teams: 12, slot: 3 });
    store.setItem(EXTRAS, '{"maxKeepers":4}');

    expect(chooseLeague(store, ESPN)).toMatchObject({ teams: 10, slot: 7 });
    expect(store.getItem(EXTRAS)).toBe('{"maxKeepers":2}');
    expect(store.getItem("ontheclock.league.platform.v1")).toBe("espn");
    expect(chooseLeague(store, SLEEPER)).toMatchObject({ teams: 12, slot: 3 });
    expect(store.getItem(EXTRAS)).toBe('{"maxKeepers":4}');
    expect(store.getItem("ontheclock.league.platform.v1")).toBe("sleeper");
    expect(store.getItem("ontheclock.league.v1")).toContain("someone");
  });

  it("keeps typed rules as a choice the League page doesn't override", () => {
    const store = old();
    chooseLeague(store, SLEEPER);
    chooseLeague(store, { kind: "typed" });
    edit(store, { teams: 14 });
    expect(loadSetupWithLeague(store).source).toEqual({ kind: "typed" });
    chooseLeague(store, ESPN);
    expect(chooseLeague(store, { kind: "typed" }).teams).toBe(14);
  });

  it("keeps eight and lets the one used longest ago go", () => {
    const store = new Store();
    for (let i = 1; i <= MAX_SETUPS + 1; i++)
      saveSetup(store, { ...loadSetup(store), source: { kind: "espn", id: String(i) } });
    const keys = keptSetups(store).map((one) => one.key);
    expect(keys).toHaveLength(MAX_SETUPS);
    expect(keys).toContain("espn 9");
    expect(keys).not.toContain("typed");
    expect(keys).not.toContain("espn 0");
  });

  it("still saves the league in use when the store is full or damaged", () => {
    const store = old();
    store.setItem(SETUPS_KEY, "nonsense");
    expect(chooseLeague(store, SLEEPER).source).toEqual(SLEEPER);
    const full = old();
    const write = full.setItem.bind(full);
    full.setItem = (key, value) => {
      if (key === SETUPS_KEY) throw new Error("full");
      write(key, value);
    };
    edit(full, { slot: 2 });
    expect(loadSetup(full).slot).toBe(2);
    const blocked = {
      getItem: (): string => {
        throw new Error("blocked");
      },
      setItem: (): void => {
        throw new Error("blocked");
      },
    };
    expect(() => chooseLeague(blocked, ESPN)).not.toThrow();
    expect(switchEntries(blocked, loadSetup(new Store()))).toEqual([]);
  });

  it("forgets a Yahoo league's preparation with the rest of Yahoo", () => {
    const store = old();
    chooseLeague(store, { kind: "yahoo", id: "77" });
    chooseLeague(store, ESPN);
    forgetYahoo(() => store, { cookie: "" });
    expect(keptSetups(store).map((one) => one.key)).not.toContain("yahoo 77");
  });
});

describe("a link that names a league", () => {
  it("goes over to it, keeping what the other had", () => {
    const store = old();
    followLink(store, "900000000000000001", null);
    expect(loadSetup(store).source.kind).toBe("sleeper");
    followLink(store, null, "123456");
    expect(loadSetup(store)).toMatchObject({ slot: 7 });
  });

  it("saves nothing on a first visit or for a number that is none", () => {
    const fresh = new Store();
    followLink(fresh, "900000000000000001", null);
    expect(fresh.map.size).toBe(0);
    const store = old();
    followLink(store, "abc", null);
    expect(loadSetup(store).source).toEqual(ESPN);
  });
});

describe("the switch", () => {
  const show = (store: Store) => {
    const say = vi.fn();
    const onChange = vi.fn();
    const props = { setup: loadSetup(store), storage: store, say, onChange };
    render(<LeagueSwitch {...(props as unknown as Parameters<typeof LeagueSwitch>[0])} />);
    return onChange;
  };

  it("is not there for one league", () => {
    const store = new Store();
    edit(store, { source: ESPN });
    show(store);
    expect(screen.queryByRole("group")).toBeNull();
  });

  it("names both, marks the one in use and goes to the other in one tap", () => {
    const store = old();
    const onChange = show(store);
    const espn = screen.getByRole("button", { name: /Paper Lanterns/ });
    expect(espn.getAttribute("aria-pressed")).toBe("true");
    expect(screen.getByRole("button", { name: /My own rules/ })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Gravy Boat/ }));
    expect(onChange.mock.calls[0]?.[0]).toMatchObject({ source: SLEEPER });
  });

  it("is a menu past three, with the soonest draft first and its day", () => {
    const store = old();
    store.setItem(
      "ontheclock.league.drafts.v1",
      JSON.stringify({
        at: 0,
        drafts: [
          {
            platform: "sleeper",
            leagueId: "900000000000000002",
            name: "Third",
            start: Date.UTC(2027, 7, 24, 18),
          },
        ],
      }),
    );
    const onChange = show(store);
    const menu = screen.getByRole<HTMLSelectElement>("combobox");
    expect(menu.options[0]?.textContent).toBe("Third (Sleeper · Aug 24)");
    fireEvent.change(menu, { target: { value: "typed" } });
    expect(onChange.mock.calls[0]?.[0]).toMatchObject({ source: { kind: "typed" } });
  });
});
