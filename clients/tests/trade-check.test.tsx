// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { requestBody, verdict } from "../src/tradecheck/load";
import { TradeCheckApp } from "../src/tradecheck/TradeCheckApp";
import { DEFAULT_SETUP } from "../src/site/league-setup";

afterEach(cleanup);

const player = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "KC",
});

const ANSWER = {
  week: 9,
  weeksCounted: 6,
  change: 6.6,
  withTeam: false,
  give: [{ ...player("1", "Old Back"), injury: null, worth: 2 }],
  get: [{ ...player("2", "New Back"), injury: "Questionable", worth: 8.6 }],
  dropped: [],
  projectionsAt: null,
  notes: [],
};

function server(answer: { status: number; body: unknown }) {
  return vi.fn((url: string, _init: { body?: string }) => {
    const found = url.includes("/keepers/players")
      ? {
          status: 200,
          body: url.includes("Old") ? [player("1", "Old Back")] : [player("2", "New Back")],
        }
      : url.includes("/trade-check")
        ? answer
        : { status: 404, body: {} };
    return Promise.resolve({ status: found.status, json: () => Promise.resolve(found.body) });
  });
}

const store = () => ({ getItem: () => null, setItem: () => {}, removeItem: () => {} });

async function add(label: string, typed: string, name: string): Promise<void> {
  fireEvent.input(screen.getByLabelText(label), { target: { value: typed } });
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(name) }));
}

describe("the trade check's words and question", () => {
  it("says who gets more, a week, and calls a small gap even", () => {
    expect(verdict(6.6, 6)).toBe("You get more, by 1.1 points a week");
    expect(verdict(-6.6, 6)).toBe("You give more, by 1.1 points a week");
    expect(verdict(0.4, 6)).toBe("About even for you");
  });

  it("asks about the league's own spots", () => {
    const setup = {
      ...DEFAULT_SETUP,
      teams: 12,
      slots: { QB: 1, RB: 2, WR: 3, TE: 1, FLEX: 1, SUPER_FLEX: 1, BN: 6 },
    };
    const body = requestBody(setup, ["1"], ["2"], []);
    expect(body.teams).toBe(12);
    expect(body.spots).toEqual({
      qb: 1,
      rb: 2,
      wr: 3,
      te: 1,
      flex: 1,
      superflex: 1,
      k: 0,
      dst: 0,
      bench: 6,
    });
  });
});

describe("the trade check page", () => {
  it("finds both players and shows who gets more", async () => {
    const fetch = server({ status: 200, body: ANSWER });
    render(<TradeCheckApp serverUrl="https://h.test" storage={store()} fetch={fetch} />);
    const check = screen.getByRole("button", { name: "Check the trade" });
    expect(check).toHaveProperty("disabled", true);
    await add("Add a player you give", "Old", "Old Back");
    await add("Add a player you get", "New", "New Back");
    fireEvent.click(check);
    expect(await screen.findByText("You get more, by 1.1 points a week")).toBeTruthy();
    expect(screen.getByText("Questionable")).toBeTruthy();
    const sent = fetch.mock.calls.find(([url]) => url.endsWith("/trade-check"));
    expect(JSON.parse(sent?.[1].body ?? "{}")).toMatchObject({ give: ["1"], get: ["2"] });
    // A change to the trade takes the old answer away.
    fireEvent.click(screen.getByRole("button", { name: "Remove New Back" }));
    await waitFor(() => expect(screen.queryByText(/You get more/)).toBeNull());
  });

  it("shows the server's reason when it can't answer", async () => {
    const fetch = server({
      status: 409,
      body: { detail: "The trade check opens with week 1 of the season." },
    });
    render(<TradeCheckApp serverUrl="https://h.test" storage={store()} fetch={fetch} />);
    await add("Add a player you give", "Old", "Old Back");
    await add("Add a player you get", "New", "New Back");
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    expect((await screen.findByRole("alert")).textContent).toMatch(/opens with week 1/);
  });
});
