/** A different key clears the saved league, and an open page shows that, not what it held. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { BoardApp } from "../src/board/BoardApp";
import { CheatSheetApp } from "../src/cheatsheet/CheatSheetApp";
import { KeepersApp } from "../src/keepers/KeepersApp";
import { LeagueApp } from "../src/league/LeagueApp";
import { loadChoice, saveChoice } from "../src/league/load";
import { ScoutingApp } from "../src/scouting/ScoutingApp";
import { DEFAULT_SETUP, loadSetup, saveSetup } from "../src/site/league-setup";
import { loadReady, rememberFacts } from "../src/site/ready";

class Memory {
  data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
  removeItem(key: string): void {
    this.data.delete(key);
  }
}

const SERVER = "https://otc.example";
const ESPN = { kind: "espn" as const, id: "424242", name: "Mine" };
const denied = (): Promise<{ status: number; json: () => Promise<unknown> }> =>
  Promise.resolve({ status: 401, json: () => Promise.resolve({}) });

/** A browser where key-a saved a 12-team league with draft spot 7. */
function saved(): Memory {
  const store = new Memory();
  store.setItem(
    "ontheclock.dashboard.v1",
    JSON.stringify({ token: "key-a", draftId: null, slots: {} }),
  );
  saveSetup(store, { ...DEFAULT_SETUP, teams: 12, slot: 7, settingsRead: true, source: ESPN });
  return store;
}

async function typeKey(): Promise<void> {
  fireEvent.input(await screen.findByLabelText("Access key"), { target: { value: "key-b" } });
  fireEvent.click(screen.getByRole("button", { name: "Use this key" }));
}

afterEach(cleanup);

describe("a different key typed on an open page", () => {
  it("Board starts clean", async () => {
    const store = saved();
    render(<BoardApp serverUrl={SERVER} storage={store} fetch={denied} />);
    expect(document.body.textContent).toContain("pick 7");
    await typeKey();
    await waitFor(() => expect(document.body.textContent).not.toContain("pick 7"));
    expect(loadSetup(store).slot).toBe(0);
  });

  it("Board's Get ready list starts clean", async () => {
    const store = saved();
    rememberFacts(store, "espn:424242", {
      dateMs: Date.now() + 5 * 86_400_000,
      readAt: Date.now(),
      drafted: false,
    });
    render(<BoardApp serverUrl={SERVER} storage={store} fetch={denied} />);
    // The kept date makes the row's tag a way to the list on the Draft page.
    expect(screen.getByRole("link", { name: /to do$/ })).toBeTruthy();
    await typeKey();
    await waitFor(() => expect(screen.queryByRole("link", { name: /to do$/ })).toBeNull());
    expect(loadReady(store).facts).toEqual({});
  });

  it("Cheat sheet starts clean", async () => {
    const store = saved();
    render(<CheatSheetApp serverUrl={SERVER} storage={store} fetch={denied} />);
    // The read league's sheet is asked for first; refused, the form comes.
    fireEvent.click(await screen.findByText("A Sleeper draft"));
    fireEvent.input(screen.getByLabelText("Sleeper draft link or ID"), {
      target: { value: "1180000000000000001" },
    });
    fireEvent.click(screen.getByText("Find the teams"));
    await typeKey();
    await waitFor(() => expect(loadSetup(store).slot).toBe(0));
    expect(document.body.textContent).not.toContain("pick 7");
  });

  it("Keepers starts clean", async () => {
    const store = saved();
    render(<KeepersApp serverUrl={SERVER} storage={store} fetch={denied} />);
    fireEvent.input(screen.getByLabelText("Add a player (type a name)"), {
      target: { value: "ann" },
    });
    await typeKey();
    await waitFor(() => expect(document.body.textContent).not.toContain("pick 7"));
  });

  it("Scouting starts clean", async () => {
    const store = saved();
    render(<ScoutingApp serverUrl={SERVER} storage={store} fetch={denied} />);
    await typeKey();
    await waitFor(() => expect(document.body.textContent).not.toContain("pick 7"));
    expect(loadSetup(store).slot).toBe(0);
  });

  it("League page forgets the chosen league", async () => {
    const store = saved();
    saveChoice(store, { leagueId: "1180000000000000009", username: "me" });
    render(
      <LeagueApp serverUrl={SERVER} storage={store} fetch={denied} now={() => 1798113600000} />,
    );
    await typeKey();
    await screen.findByRole("heading", { name: "Find your team" });
    expect(loadChoice(store)).toBeNull();
    expect(loadSetup(store).slot).toBe(0);
  });
});
