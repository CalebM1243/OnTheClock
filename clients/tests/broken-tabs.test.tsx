/** One tab that breaks leaves the rest working: on the League page and in the panel
 * (#1345). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { forgetReported, setOutbox, type PageError } from "../src/core/reports";
import { buildView } from "../src/core/view";
import { LeagueApp } from "../src/league/LeagueApp";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { Panel } from "../src/ui/Panel";
import { NOW, demoState } from "./helpers";
import { startOn } from "./more-tabs";

vi.mock("../src/league/OpponentsGate", () => ({
  OpponentsGate: (props: { tab: { id: string } }) => {
    if (props.tab.id === "lineup") throw new TypeError("an odd league");
    return <p>the {props.tab.id} tab</p>;
  },
}));

const sent: PageError[] = [];
beforeEach(() => {
  sent.length = 0;
  forgetReported();
  setOutbox({
    base: "https://app.test/app/",
    page: () => "panel",
    shared: () => undefined,
    pageError: (report) => sent.push(report),
  });
  vi.spyOn(console, "error").mockImplementation(() => undefined);
});
afterEach(() => {
  cleanup();
  setOutbox(null);
  vi.restoreAllMocks();
});

describe("a League tab that breaks", () => {
  it("says so under working tab buttons, tells once, and another tab opens", async () => {
    const store = new Map<string, string>();
    const storage = {
      getItem: (k: string) => store.get(k) ?? null,
      setItem: (k: string, v: string) => void store.set(k, v),
    };
    storage.setItem("ontheclock.dashboard.v1", JSON.stringify({ token: "t".repeat(20) }));
    savePlatform(storage, "espn");
    storage.setItem("ontheclock.league.espn.v1", "1249989");
    const fetch: LeagueFetch = () =>
      Promise.resolve({ status: 404, json: () => Promise.resolve({}) });
    render(
      <LeagueApp
        serverUrl="https://x.test"
        storage={storage}
        fetch={fetch}
        now={() => Date.now()}
        tabHistory={startOn("lineup")}
      />,
    );
    await screen.findByText("Lineup stopped working");
    expect(sent.map((report) => [report.page, report.type])).toEqual([
      ["league-lineup", "TypeError"],
    ]);
    fireEvent.click(screen.getByRole("button", { name: "Waivers" }));
    expect(await screen.findByText("the waivers tab")).toBeTruthy();
    expect(screen.queryByText("Lineup stopped working")).toBeNull();
  });
});

describe("a panel tab that breaks", () => {
  it("leaves the clock and the tabs, and another tab opens", async () => {
    const view = {
      ...buildView(demoState(), 7, NOW),
      advice: { status: "ready", fresh: true } as never,
    };
    render(<Panel view={view} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);
    await screen.findByText(/ stopped working$/);
    expect(screen.getByText("You're on the clock")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: /Opponents/ }));
    expect(screen.queryByText(/ stopped working$/)).toBeNull();
    expect(sent).toHaveLength(1);
  });
});
