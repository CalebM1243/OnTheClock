/** Keepers for a league that keeps nobody, and Prep's link for it (issues #1451, #3155). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { KeepersApp } from "../src/keepers/KeepersApp";
import { readState } from "../src/league/draft-state";
import { saveChoice } from "../src/league/load";
import { keepersHidden, rememberAnyway, rememberKind, startsFresh } from "../src/site/league-kind";
import { DEFAULT_SETUP, saveSetup, type Source } from "../src/site/league-setup";
import { PageHeader } from "../src/site/PageHeader";

const ID = "1180208371531350016";

function store() {
  const data = new Map<string, string>();
  return {
    getItem: (k: string) => data.get(k) ?? null,
    setItem: (k: string, v: string) => void data.set(k, v),
  };
}

const fetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve([]) });

const named = (source: Source) => {
  const s = store();
  saveSetup(s, { ...DEFAULT_SETUP, source });
  return s;
};
const SUNDAY: Source = { kind: "sleeper", id: ID, name: "Sunday Crew" };

const page = (storage: ReturnType<typeof store>, search = "") =>
  render(
    <KeepersApp serverUrl="https://otc.example" storage={storage} fetch={fetch} search={search} />,
  );

afterEach(() => {
  cleanup();
  window.localStorage.clear();
});

const FORM = "Players you may keep";

describe("Keepers", () => {
  it("says a redraft league keeps nobody instead of showing the form", () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "redraft");
    page(s);
    expect(
      screen.getByRole("heading", { name: "Sunday Crew starts fresh every year" }),
    ).toBeTruthy();
    expect(screen.getByText("There is nobody to keep, so nothing to work out here.")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Choose another league" })).toBeTruthy();
    expect(screen.queryByText(FORM)).toBeNull();
  });

  it("says a dynasty league keeps everyone, and leads to Dynasty values", () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "dynasty");
    page(s);
    expect(screen.getByRole("heading", { name: "Sunday Crew is a dynasty league" })).toBeTruthy();
    // The page's own link and the footer's both have the page's name.
    for (const link of screen.getAllByRole("link", { name: "Dynasty values" }))
      expect(link.getAttribute("href")).toBe("/app/dynasty/");
    expect(screen.queryByText(FORM)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Work it out anyway" }));
    expect(screen.getByText(FORM)).toBeTruthy();
  });

  it("shows today's page for a keeper league", () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "keeper");
    page(s);
    expect(screen.getByText(FORM)).toBeTruthy();
    expect(screen.queryByText(/starts fresh/)).toBeNull();
  });

  it("shows today's page when the kind isn't known, for ESPN and with no league", () => {
    for (const s of [named(SUNDAY), named({ kind: "espn", id: "424242" }), store()]) {
      page(s);
      expect(screen.getByText(FORM)).toBeTruthy();
      cleanup();
    }
  });

  it("takes the name from the League page's choice for a league typed nowhere else", () => {
    const s = store();
    saveChoice(s, { leagueId: ID, username: "someone", name: "Office" });
    rememberKind(s, ID, "redraft");
    page(s);
    expect(screen.getByRole("heading", { name: "Office starts fresh every year" })).toBeTruthy();
  });

  it("opens the page anyway, and remembers that for the league", async () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "redraft");
    page(s);
    fireEvent.click(screen.getByRole("button", { name: "Work it out anyway" }));
    expect(screen.getByText(FORM)).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.id).toBe("otk-players"));
    cleanup();
    page(s); // the next visit
    expect(screen.getByText(FORM)).toBeTruthy();
  });

  it("shows the form for a link that brings keepers", () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "redraft");
    page(s, "?k=3%7CSome+Player");
    expect(screen.getByText(FORM)).toBeTruthy();
  });
});

describe("Prep's links", () => {
  const links = () =>
    [...screen.getByRole("navigation", { name: "Prep pages" }).querySelectorAll("a")].map(
      (a) => a.textContent,
    );
  const save = (source: Source, kind: "redraft" | "keeper") => {
    saveSetup(window.localStorage, { ...DEFAULT_SETUP, source });
    rememberKind(window.localStorage, ID, kind);
  };

  it("lists Keepers last for a redraft league, on every Prep page", () => {
    save(SUNDAY, "redraft");
    render(<PageHeader page="board" />);
    expect(links()).toEqual(["Board", "Rookies", "Practice", "Scouting", "Sheet"]);
  });

  it("keeps the usual order for a keeper league", () => {
    save(SUNDAY, "keeper");
    render(<PageHeader page="board" />);
    expect(links()).toEqual(["Board", "Rookies", "Practice", "Keepers", "Scouting", "Sheet"]);
  });

  it("changes no link while the page is open", () => {
    save(SUNDAY, "keeper");
    const { rerender } = render(<PageHeader page="board" />);
    rememberKind(window.localStorage, ID, "redraft");
    rerender(<PageHeader page="board" line="Players" />);
    expect(links()).toEqual(["Board", "Rookies", "Practice", "Keepers", "Scouting", "Sheet"]);
    cleanup();
    render(<PageHeader page="scouting" />);
    expect(links()).toEqual(["Board", "Rookies", "Practice", "Scouting", "Sheet"]);
  });

  it("lists it for a league that keeps nobody once keepers were typed, or asked for", () => {
    for (const key of ["ontheclock.keepers.mine.v1", "ontheclock.practice.kept.v1"]) {
      const s = named(SUNDAY);
      rememberKind(s, ID, "redraft");
      s.setItem(key, JSON.stringify({ [`sleeper:${ID}`]: [] }));
      expect(keepersHidden(s)).toBe(false);
    }
    const s = named(SUNDAY);
    rememberKind(s, ID, "redraft");
    rememberAnyway(s, ID);
    expect(keepersHidden(s)).toBe(false);
  });

  it("keeps the usual order with no league, an ESPN one, or storage that is blocked", () => {
    expect(keepersHidden(store())).toBe(false);
    expect(keepersHidden(named({ kind: "espn", id: ID }))).toBe(false);
    const blocked = () => {
      throw new Error("blocked");
    };
    expect(keepersHidden({ getItem: blocked })).toBe(false);
  });

  it("goes by the League page's choice when Your league names none", () => {
    const s = store();
    saveChoice(s, { leagueId: ID, username: "someone" });
    rememberKind(s, ID, "redraft");
    expect(keepersHidden(s)).toBe(true);
  });

  it("keeps only the newest 20 leagues' kinds", () => {
    const s = store();
    for (let i = 1; i <= 25; i++) rememberKind(s, String(i), "redraft");
    expect(startsFresh(s, "1")).toBe(false);
    expect(startsFresh(s, "25")).toBe(true);
  });
});

describe("what the League page reads", () => {
  it("carries the league's kind before the draft too, which is when it is asked", () => {
    for (const status of ["pre_draft", "drafting", "in_season", "complete"]) {
      expect(readState({ status, leagueKind: "redraft" })?.leagueKind).toBe("redraft");
    }
    expect(readState({ status: "pre_draft", leagueKind: "keeper" })?.leagueKind).toBe("keeper");
    expect(readState({ status: "pre_draft", leagueKind: "best" })?.leagueKind).toBeUndefined();
  });
});

describe("Keepers in a guillotine league", () => {
  it("says nobody is kept, leaves Keepers out of Prep, and still works it out when asked", () => {
    const s = named(SUNDAY);
    rememberKind(s, ID, "guillotine");
    expect(keepersHidden(s)).toBe(true);
    page(s);
    expect(
      screen.getByRole("heading", { name: "Sunday Crew starts fresh every year" }),
    ).toBeTruthy();
    expect(screen.queryByText(FORM)).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Work it out anyway" }));
    expect(screen.getByText(FORM)).toBeTruthy();
  });
});
