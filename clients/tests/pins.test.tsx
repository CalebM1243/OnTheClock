import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { EverythingApp } from "../src/everything/EverythingApp";
import { rememberPlay } from "../src/league/kind";
import { saveChoice } from "../src/league/load";
import { besidePages, nowPages, SECTION_OF } from "../src/league/more-layout";
import { MoreList } from "../src/league/MoreList";
import { MORE } from "../src/league/more-meta";
import { rowsFor } from "../src/site/jump-players";
import { MAX_PINS, movedPin, pins, PINS_KEY, toggled } from "../src/site/pinned";

afterEach(cleanup);

class Store {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

const blocked = {
  getItem: (): never => {
    throw new Error("blocked");
  },
  setItem: (): never => {
    throw new Error("blocked");
  },
};

const at = (day: string): number => Date.parse(`${day}T18:00:00Z`);
const LEAGUE = "1180000000000000001";
const tab = (id: string): string => `/app/league/#${id}`;

function more(storage: Store | typeof blocked = new Store(), now = at("2026-09-24")) {
  const picked: string[] = [];
  // A league whose kind is known: the rows about games are then there.
  if (storage instanceof Store) {
    saveChoice(storage, { leagueId: LEAGUE, username: "someone", name: "Office" });
    rememberPlay(storage, `sleeper:${LEAGUE}`, "usual");
  }
  render(
    <MoreList
      serverUrl="https://otc.example"
      storage={storage}
      fetch={() => new Promise(() => undefined)}
      token=""
      platform="sleeper"
      now={() => now}
      onPick={(id) => picked.push(id)}
    />,
  );
  return picked;
}

const group = (name: string): HTMLElement =>
  screen.getByRole("heading", { name }).parentElement as HTMLElement;
const names = (name: string): (string | null)[] =>
  within(group(name))
    .getAllByRole("button")
    .map((b) => b.getAttribute("aria-label"));
const edit = (): boolean => fireEvent.click(screen.getByRole("button", { name: "Edit" }));
const press = (name: string): boolean => fireEvent.click(screen.getByRole("button", { name }));

describe("pinned pages", () => {
  it("keeps good addresses only, six at most, and survives bad storage", () => {
    const store = new Store();
    store.setItem(PINS_KEY, JSON.stringify([tab("luck"), 3, "https://x/", tab("luck")]));
    expect(pins(store)).toEqual([tab("luck")]);
    store.setItem(PINS_KEY, "{");
    expect(pins(store)).toEqual([]);
    expect(pins(blocked)).toEqual([]);
    const six = Array.from({ length: MAX_PINS }, (_, n) => tab(String(n)));
    expect(toggled(six, tab("more"))).toBeNull();
    expect(toggled(six, tab("0"))).toHaveLength(5);
  });

  it("moves a pin past a hidden one", () => {
    const list = ["a", "hidden", "c"];
    expect(movedPin(list, "c", -1, ["a", "c"])).toEqual(["c", "hidden", "a"]);
    expect(movedPin(list, "a", -1, ["a", "c"])).toBe(list);
    expect(movedPin(list, "gone", 1, ["a", "c"])).toBe(list);
  });
});

describe("More", () => {
  it("has a group for every page", () => {
    expect(Object.keys(SECTION_OF).sort()).toEqual(Object.keys(MORE).sort());
  });

  it("puts on top what matters by the date", () => {
    expect(nowPages(at("2026-09-24"))).toContain("claims"); // week 3
    expect(nowPages(at("2026-12-24"))[0]).toBe("odds"); // week 16
    expect(nowPages(at("2027-01-12"))[0]).toBe("recap"); // after the final
    expect(nowPages(at("2027-07-15"))).toEqual(["recap", "awards", "draft"]);
    // Before a draft there is no season to look back on, from the first of August.
    expect(nowPages(at("2027-08-03"))).toEqual(["season-preview", "managers", "rules"]);
    for (const day of ["2026-09-24", "2026-12-24", "2027-01-12", "2027-08-03"])
      for (const page of nowPages(at(day))) expect(Object.keys(MORE)).toContain(page);
  });

  it("looks back once this league's season is over, before the calendar says so", () => {
    expect(nowPages(at("2027-01-05"))[0]).toBe("odds");
    expect(nowPages(at("2027-01-05"), true)[0]).toBe("recap");
  });

  it("offers the player and NFL pages that fit the time of year", () => {
    const offered = (day: string, over = false) => besidePages(at(day), over).map((p) => p.href);
    expect(offered("2026-11-12")).toEqual(
      expect.arrayContaining(["/app/today/", "/app/injuries/", "/app/roles/"]),
    );
    expect(offered("2026-11-12")).not.toContain("/app/nfl-playoffs/");
    expect(offered("2027-01-05", true)[0]).toBe("/app/nfl-playoffs/");
    expect(offered("2027-01-20")[0]).toBe("/app/nfl-playoffs/");
    expect(offered("2027-03-20")).toContain("/app/today/"); // moves and depth charts are inside it
    expect(offered("2027-03-20")).not.toContain("/app/moves/");
    expect(offered("2027-03-20")).not.toContain("/app/roles/");
    expect(offered("2027-08-20")[0]).toBe("/app/preseason/");
    const kept = besidePages(at("2027-03-20"), false, ["/app/roles/"]);
    expect(kept.map((p) => p.href)).toContain("/app/roles/"); // pinned: there all year
    for (const day of ["2026-11-12", "2027-01-20", "2027-03-20", "2027-08-20"])
      // Six at most, so that More stays within two phone screens.
      expect(offered(day).length, day).toBeLessThanOrEqual(6);
  });

  it("links to a page beside League, and pins it like the others", () => {
    const store = new Store();
    more(store);
    // A page under Players is behind "All about players", and still here to pin (#3154).
    expect(screen.queryByRole("link", { name: "Player news" })).toBeNull();
    edit();
    press("Player news, not pinned");
    expect(pins(store)).toEqual(["/app/today/"]);
    press("Done");
    expect(screen.getAllByRole("link", { name: "Player news" })).toHaveLength(1);
    expect(screen.getByRole("heading", { name: "Yours" })).toBeTruthy();
  });

  it("shows three pages beside League at most, then the way to the players' pages", () => {
    more();
    const block = screen.getByRole("heading", { name: "Players and the NFL" }).parentElement;
    const links = [...(block?.querySelectorAll("a") ?? [])];
    expect(links.length).toBeLessThanOrEqual(4);
    expect(links.at(-1)?.textContent).toBe("All about players");
    expect(links.at(-1)?.getAttribute("href")).toBe("/app/today/");
    const under = ["/app/today/", "/app/player-stats/", "/app/injuries/", "/app/teams/"];
    for (const link of links.slice(0, -1)) expect(under).not.toContain(link.getAttribute("href"));
    // Typing still finds one the block leaves out.
    fireEvent.input(screen.getByRole("searchbox"), { target: { value: "practice report" } });
    expect(screen.getByRole("link", { name: "Practice report" })).toBeTruthy();
  });

  it("shows every page once", () => {
    more();
    const all = screen
      .getAllByRole("button")
      .map((b) => b.getAttribute("aria-label"))
      .filter((label): label is string => label !== null);
    expect(new Set(all).size).toBe(all.length);
    expect(names("Now")).toContain("Standings");
    expect(names("The league")).not.toContain("Standings");
  });

  it("pins, orders and unpins, and keeps it", () => {
    const store = new Store();
    const picked = more(store);
    edit();
    press("Luck, not pinned");
    press("Standings, not pinned");
    expect(names("Yours").filter((n) => n?.endsWith(", pinned"))).toEqual([
      "Luck, pinned",
      "Standings, pinned",
    ]);
    press("Move Standings up");
    expect(pins(store)).toEqual([tab("standings"), tab("luck")]);
    press("Luck, pinned");
    expect(pins(store)).toEqual([tab("standings")]);
    expect(picked).toEqual([]); // editing opens nothing
    press("Done");
    press("Standings");
    expect(picked).toEqual(["standings"]);
    cleanup();
    more(store);
    expect(names("Yours")).toEqual(["Standings"]);
  });

  it("says so at the seventh pin, and works with storage blocked", () => {
    more(blocked);
    edit();
    for (const name of [
      "Waiver results",
      "NFL games",
      "Who is hurt",
      "Managers",
      "Awards",
      "Season recap",
    ])
      press(`${name}, not pinned`);
    press("Week recap, not pinned");
    expect(screen.getByText("Six pages at most. Unpin one first.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Week recap, not pinned" })).toBeTruthy();
  });

  it("says where the pins are when Everything's fill the six", () => {
    const store = new Store();
    store.setItem(PINS_KEY, JSON.stringify([1, 2, 3, 4, 5, 6].map((n) => `/app/page-${n}/`)));
    more(store);
    edit();
    press("Week recap, not pinned");
    expect(screen.getByRole("status").textContent).toBe(
      "Six pages are pinned, some only on Everything. Unpin one there first.",
    );
  });

  it("finds a page as you type", () => {
    more();
    const box = screen.getByRole("searchbox", { name: "Find a page" });
    fireEvent.input(box, { target: { value: "luck gave" } });
    expect(names("Found")).toEqual(["Luck"]);
    fireEvent.input(box, { target: { value: "zzzz" } });
    expect(screen.getByText("No page fits that. Try a shorter word.")).toBeTruthy();
  });
});

describe("pins beside More", () => {
  it("leads Everything with Yours, and keeps the page in its group", () => {
    const store = new Store();
    render(<EverythingApp storage={store} now={new Date(at("2026-09-24"))} />);
    expect(screen.queryByRole("region", { name: "Yours" })).toBeNull();
    edit();
    fireEvent.click(screen.getAllByRole("button", { name: "Luck, not pinned" })[0] as Element);
    const yours = screen.getByRole("region", { name: "Yours" });
    expect(within(yours).getByRole("button", { name: "Luck, pinned" })).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Luck, pinned" }).length).toBeGreaterThan(1);
  });

  it("leads site search while nothing is typed, each page once", () => {
    const rows = rowsFor({
      typed: "",
      grades: false,
      find: null,
      lately: [],
      pages: [tab("luck"), tab("awards")],
      pinned: [tab("luck"), "/app/gone/"],
      store: new Store(),
    });
    expect(rows[0]?.head).toBe("Yours");
    expect(rows[0]?.href).toBe(tab("luck"));
    expect(rows.filter((row) => row.href === tab("luck"))).toHaveLength(1);
  });
});
