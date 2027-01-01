/** The draft spot chosen above Start on the practice page (#1370): for this draft only. */
import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PracticeFetch } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";
import { IDLE_HOURS, SetupForm } from "../src/practice/Setup";
import { DEFAULT_SETUP, saveSetup, SETUP_KEY, type LeagueSetup } from "../src/site/league-setup";

import { spotGroup, spotNames, spotRadios, spotValue, tapSpot } from "./spot-buttons";

afterEach(cleanup);

const SLEEPER = "1180000000000000001";
const ESPN = {
  leagueId: "22",
  name: "Family",
  teams: 14,
  draftType: "snake",
  yourTeam: "Mine",
};
const refuse = { status: 422, json: () => Promise.resolve({ detail: "stop here" }) };

/** A server that has the leagues and refuses every start, so the form stays open. */
function server(espn: object = ESPN) {
  const starts: Record<string, unknown>[] = [];
  const fetch = vi.fn<PracticeFetch>((url, init) => {
    const ok = (body: unknown) =>
      Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
    if (url.endsWith("/espn-leagues")) return ok([espn]);
    if (url.includes("/leagues/")) {
      const teams = Array.from({ length: 10 }, (_, i) => ({
        teamId: `${i + 1}`,
        name: `T${i + 1}`,
      }));
      return ok({ teams });
    }
    if (init.method === "POST") {
      starts.push(JSON.parse(init.body ?? "{}") as Record<string, unknown>);
      return Promise.resolve(refuse);
    }
    return Promise.resolve(refuse);
  });
  return { fetch, starts };
}

function page(change: Partial<LeagueSetup>, fetch: PracticeFetch, league: string | null = null) {
  const data: Record<string, string> = {};
  const storage = {
    getItem: (key: string) => data[key] ?? null,
    setItem: (key: string, value: string) => void (data[key] = value),
  };
  saveSetup(storage, { ...DEFAULT_SETUP, ...change });
  const saved = data[SETUP_KEY];
  const { container } = render(
    <PracticeApp
      serverUrl="https://otc.example"
      storage={storage}
      fetch={fetch}
      leagueFromAddress={league}
    />,
  );
  const slot = () => (JSON.parse(data[SETUP_KEY] ?? "{}") as Partial<LeagueSetup>).slot;
  return { container, slot, unchanged: () => data[SETUP_KEY] === saved };
}

const picks = () => document.querySelector(".otp-spots-picks")?.textContent;
const chosen = () =>
  spotRadios()
    .find((r) => r.checked)
    ?.getAttribute("aria-label");
const start = async (starts: readonly unknown[]) => {
  const before = starts.length;
  fireEvent.click(screen.getByRole("button", { name: "Start the practice draft" }));
  await waitFor(() => expect(starts).toHaveLength(before + 1));
  await screen.findByText("stop here");
};

describe("the draft spot above Start", () => {
  it("opens on the saved spot, starts from the chosen one and leaves Your league alone", async () => {
    const { fetch, starts } = server();
    const { unchanged } = page({ teams: 10, slot: 3 }, fetch);
    expect(spotValue()).toBe("3");
    // Random, then a button a team; the saved one is marked as the league's.
    expect(spotRadios()).toHaveLength(11);
    expect(spotNames().slice(0, 4)).toEqual(["Random spot", "Spot 1", "Spot 2", "Spot 3, yours"]);
    expect(picks()).toBe("Your picks: 3, 18, 23, 38, 43");
    tapSpot(7);
    expect(picks()).toBe("Your picks: 7, 14, 27, 34, 47");
    await start(starts);
    expect(starts[0]).toMatchObject({ teams: 10, slot: 7 });
    expect(unchanged()).toBe(true);
  });

  it("is Random when no spot is saved, and Random sends none", async () => {
    const { fetch, starts } = server();
    page({ slot: 0 }, fetch);
    expect(chosen()).toBe("Random spot");
    expect(picks()).toBe("You'll get a spot when the draft starts.");
    tapSpot(4);
    tapSpot(0);
    await start(starts);
    expect(starts[0]?.slot).toBeNull();
    expect(screen.queryByText(/Leave the draft spot empty/)).toBeNull();
  });

  it("goes back to Random when the league gets fewer teams than the chosen spot", () => {
    const form = (teams: number) => (
      <SetupForm
        setup={{ ...DEFAULT_SETUP, teams }}
        api={{ fetch: server().fetch, baseUrl: "https://otc.example", token: "k" }}
        tab={null}
        onStarted={() => undefined}
      />
    );
    const { rerender } = render(form(12));
    tapSpot(11);
    expect(spotValue()).toBe("11");
    rerender(form(10));
    expect(spotValue()).toBe("0");
  });

  it("follows a new spot in Your league", () => {
    const form = (slot: number) => (
      <SetupForm
        setup={{ ...DEFAULT_SETUP, slot }}
        api={{ fetch: server().fetch, baseUrl: "https://otc.example", token: "k" }}
        tab={null}
        onStarted={() => undefined}
      />
    );
    const { rerender } = render(form(2));
    tapSpot(5);
    rerender(form(9));
    expect(spotValue()).toBe("9");
  });

  it("counts a linear Sleeper league's picks the same way every round", async () => {
    page({ source: { kind: "sleeper", id: SLEEPER }, slot: 3, linear: true }, server().fetch);
    await screen.findByText("Which team is yours?");
    expect(picks()).toBe("Your picks: 3, 13, 23, 33, 43");
  });

  it("is one radio group: the buttons share a name, for one Tab stop and the arrows", () => {
    page({ teams: 12, slot: 4 }, server().fetch);
    expect(new Set(spotRadios().map((r) => r.name))).toEqual(new Set(["otp-spot"]));
  });

  it("isn't offered in an auction; by hand it opens on the saved spot, and a tap saves another", async () => {
    const { fetch, starts } = server();
    page({ auction: true }, fetch);
    expect(spotGroup()).toBeNull();
    cleanup();
    const { unchanged } = page({ slot: 3 }, fetch);
    tapSpot(7);
    expect(unchanged()).toBe(true);
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    // The spot tried against computer teams is not the real room's.
    expect(chosen()).toBe("Spot 3, yours");
    expect(spotNames()).not.toContain("Random spot");
    await start(starts);
    expect(starts[0]).toMatchObject({ mode: "byHand", slot: 3 });
    tapSpot(8);
    expect(unchanged()).toBe(false);
    expect(chosen()).toBe("Spot 8, yours");
    await start(starts);
    expect(starts[1]).toMatchObject({ mode: "byHand", slot: 8 });
  });

  it("offers the spots by hand of an auction league's settings too, and stays an auction", async () => {
    const { fetch, starts } = server();
    page({ auction: true, teams: 12, slot: 0 }, fetch);
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    expect(spotRadios()).toHaveLength(12);
    tapSpot(12);
    await start(starts);
    expect(starts[0]).toMatchObject({ mode: "byHand", draftType: "auction", slot: 12 });
  });

  it("asks again by hand when the league gets fewer teams than the chosen spot", () => {
    const form = (teams: number) => (
      <SetupForm
        setup={{ ...DEFAULT_SETUP, teams, slot: 0 }}
        api={{ fetch: server().fetch, baseUrl: "https://otc.example", token: "k" }}
        tab={null}
        onStarted={() => undefined}
      />
    );
    const { rerender } = render(form(12));
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    tapSpot(11);
    expect(screen.queryByRole("button", { name: "Choose your draft spot" })).toBeNull();
    rerender(form(10));
    expect(spotValue()).toBeUndefined();
    expect(screen.getByRole("button", { name: "Choose your draft spot" })).toBeTruthy();
  });

  it("shows a league's own spot by hand, chosen for good, and sends none", async () => {
    const { fetch, starts } = server();
    const { container, slot } = page({ source: { kind: "espn", id: "22" }, slot: 5 }, fetch);
    await screen.findByRole("heading", { name: "Family" });
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    expect(chosen()).toBe("Spot 5, yours");
    expect(spotRadios().filter((r) => !r.disabled)).toHaveLength(1);
    // The drawn board shows it too, and its columns can't be pressed.
    fireEvent.click(container.querySelectorAll(".otp-spot-grid div")[1]!);
    expect(chosen()).toBe("Spot 5, yours");
    expect(slot()).toBe(5);
    await start(starts);
    expect(starts[0]).toMatchObject({ mode: "byHand", espnLeague: "22", slot: null });
    cleanup();
    // Not known here: the server reads the league's order, and nothing is asked.
    page({ source: { kind: "espn", id: "22" }, slot: 0 }, fetch);
    await screen.findByRole("heading", { name: "Family" });
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    expect(spotGroup()).toBeNull();
    await start(starts);
    expect(starts[1]).toMatchObject({ mode: "byHand", espnLeague: "22", slot: null });
  });

  it("opens on a Sleeper league's saved spot, marked as the league's, then any other", async () => {
    const { fetch, starts } = server();
    page({ source: { kind: "sleeper", id: SLEEPER }, slot: 3 }, fetch);
    fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
      target: { value: "4" },
    });
    expect(chosen()).toBe("Spot 3, yours");
    expect(spotRadios()).toHaveLength(10);
    await start(starts);
    expect(starts[0]).toMatchObject({ sleeperLeague: SLEEPER, team: "4", slot: 3 });
    tapSpot(9);
    await start(starts);
    expect(starts[1]).toMatchObject({ sleeperLeague: SLEEPER, team: "4", slot: 9 });
  });

  it("leaves the spot to the league when none is saved, and draws none at random there", async () => {
    const { fetch, starts } = server();
    page({ source: { kind: "sleeper", id: SLEEPER }, slot: 0 }, fetch);
    fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
      target: { value: "4" },
    });
    expect(chosen()).toBe("Same as league");
    expect(screen.queryByText("Random spot")).toBeNull();
    expect(picks()).toBe("Your league's order, or random if unset.");
    await start(starts);
    expect(starts[0]?.slot).toBeNull();
  });

  it("offers none for a league only the address names: its kind isn't known", async () => {
    page({}, server().fetch, SLEEPER);
    fireEvent.change(await screen.findByLabelText("Which team is yours?"), {
      target: { value: "4" },
    });
    expect(spotGroup()).toBeNull();
  });

  it("offers an ESPN snake league's spots, and none for its auction", async () => {
    const { fetch, starts } = server();
    page({ source: { kind: "espn", id: "22" } }, fetch);
    await screen.findByRole("heading", { name: "Family" });
    expect(spotRadios()).toHaveLength(14 + 1);
    tapSpot(14);
    await start(starts);
    expect(starts[0]).toMatchObject({ espnLeague: "22", slot: 14 });
    cleanup();
    page({ source: { kind: "espn", id: "22" } }, server({ ...ESPN, draftType: "auction" }).fetch);
    await screen.findByRole("heading", { name: "Family" });
    expect(spotGroup()).toBeNull();
  });

  const named = (id: string, slot: number, fetch: PracticeFetch) => (
    <SetupForm
      setup={{ ...DEFAULT_SETUP, source: { kind: "espn", id }, slot }}
      api={{ fetch, baseUrl: "https://otc.example", token: "k" }}
      tab={null}
      espn="22"
      onStarted={() => undefined}
    />
  );

  it("never gives a league from a link the spot saved for Your league", async () => {
    const { fetch, starts } = server();
    render(named("44", 3, fetch));
    await screen.findByRole("heading", { name: "Family" });
    expect(chosen()).toBe("Same as league");
    await start(starts);
    expect(starts[0]).toMatchObject({ espnLeague: "22", slot: null });
    cleanup();
    // The link names Your league itself: its spot counts.
    render(named("22", 3, fetch));
    await screen.findByRole("heading", { name: "Family" });
    expect(chosen()).toBe("Spot 3, yours");
  });

  it("draws no board for a league from a link that is not Your league", async () => {
    page({ teams: 12, slot: 5 }, server().fetch, SLEEPER);
    await screen.findByText("Which team is yours?");
    expect(screen.queryByRole("heading", { name: /^From spot/ })).toBeNull();
    cleanup();
    page({ slot: 5, source: { kind: "sleeper", id: SLEEPER } }, server().fetch, SLEEPER);
    await screen.findByRole("heading", { name: "From spot 5 of 10" });
  });

  it("is what the drawn board shows, and a click on a column there chooses it", () => {
    const { container } = page({ teams: 12, slot: 0 }, server().fetch);
    screen.getByText("Choose a draft spot to see your picks.");
    tapSpot(5);
    screen.getByRole("heading", { name: "From spot 5 of 12" });
    const second = container.querySelectorAll(".otp-spot-grid div")[1];
    if (second === undefined) throw new Error("no board");
    fireEvent.click(second);
    expect(spotValue()).toBe("2");
    // By hand as well: the same choice, saved.
    fireEvent.click(screen.getByRole("radio", { name: "I enter every pick" }));
    fireEvent.click(container.querySelectorAll(".otp-spot-grid div")[6]!);
    expect(chosen()).toBe("Spot 7, yours");
  });
});

describe("changing the ESPN league", () => {
  it("reads the next one after a league too big to copy", async () => {
    const big = { ...ESPN, leagueId: "20", name: "Big", teams: 20 };
    const { starts, fetch: other } = server();
    const fetch: PracticeFetch = (url, init) =>
      url.endsWith("/espn-leagues")
        ? Promise.resolve({ status: 200, json: () => Promise.resolve([big, ESPN]) })
        : other(url, init);
    const api = { fetch, baseUrl: "https://otc.example", token: "k" };
    const form = (id: string) => (
      <SetupForm
        setup={{ ...DEFAULT_SETUP, source: { kind: "espn", id } }}
        api={api}
        tab={null}
        onStarted={() => undefined}
      />
    );
    const { rerender } = render(form("20"));
    await screen.findByText("Practice takes 8 to 16 teams. Yours has 20.");
    rerender(form("22"));
    await screen.findByRole("heading", { name: "Family" });
    expect(screen.queryByText(/Yours has 20/)).toBeNull();
    expect(spotRadios()).toHaveLength(14 + 1);
    await start(starts);
    expect(starts[0]).toMatchObject({ espnLeague: "22" });
    rerender(form("20"));
    await screen.findByText("Practice takes 8 to 16 teams. Yours has 20.");
  });
});

describe("how long there is", () => {
  it("is what the server keeps an untouched draft for", () => {
    const limits = readFileSync(
      join(__dirname, "../../backend/src/ontheclock/practice/drafts.py"),
      "utf8",
    );
    expect(limits).toContain(`idle_seconds: float = ${IDLE_HOURS} * 3600.0`);
    page({}, server().fetch);
    screen.getByText(
      "There is no time limit unless you choose a pick clock. You can leave and come back within 3 hours.",
    );
  });
});
