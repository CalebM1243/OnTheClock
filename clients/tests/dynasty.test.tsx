import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DynastyView } from "../src/core/api.gen";
import { EMPTY_STATE, reduce, type DraftState } from "../src/core/state";
import { NOT_CALIBRATED, buildView, dynastyBanner, dynastyLineFor } from "../src/core/view";
import { demoDynasty, demoMessages } from "../src/demo/scenario";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState, demo } from "./helpers";

afterEach(cleanup);

function view(over: Partial<DynastyView> = {}): DynastyView {
  return {
    kind: "startup",
    pool: "all",
    calibrated: false,
    horizon: 4,
    firstSeason: 2027,
    players: [
      { playerId: "sleeper:1", age: 24.6, seasons: [210.4, 196, 180.2, 166] },
      { playerId: "sleeper:2", age: null, seasons: [120, 110, 100, 90] },
      { playerId: "sleeper:3", age: 30.1, seasons: [] },
      { playerId: "sleeper:4", age: null, seasons: [] },
    ],
    ...over,
  };
}

function dynastyState(kind: "startup" | "rookie"): DraftState {
  let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
  const [live, availability, advice] = demoMessages(demo());
  for (const message of [live, availability, demoDynasty(advice, kind)])
    state = reduce(state, { kind: "message", message });
  return state;
}

function show(state: DraftState) {
  return render(
    <Panel
      view={buildView(state, 7, NOW)}
      onChooseSlot={vi.fn()}
      onRetry={vi.fn()}
      onCollapse={vi.fn()}
      onOpenSettings={vi.fn()}
    />,
  );
}

describe("dynasty view", () => {
  it("names the draft and says the numbers are not calibrated yet", () => {
    expect(dynastyBanner(view())).toEqual({
      title: "Dynasty startup",
      calibrated: false,
      note: NOT_CALIBRATED,
    });
    expect(dynastyBanner(view({ pool: "veterans" }))?.title).toBe(
      "Dynasty startup · veterans only",
    );
    expect(dynastyBanner(view({ kind: "rookie", pool: "rookies" }))?.title).toBe(
      "Rookie draft · rookies only",
    );
    expect(dynastyBanner(view({ calibrated: true }))?.note).toBeNull();
    expect(dynastyBanner(null)).toBeNull();
    expect(dynastyBanner(undefined)).toBeNull();
  });

  it("gives each player his age and seasons, leaving out what is not known", () => {
    const shown = view();
    expect(dynastyLineFor(shown, "sleeper:1")).toBe("Age 24 · next 4 seasons 210, 196, 180, 166");
    expect(dynastyLineFor(shown, "sleeper:2")).toBe("next 4 seasons 120, 110, 100, 90");
    expect(dynastyLineFor(shown, "sleeper:3")).toBe("Age 30");
    expect(dynastyLineFor(shown, "sleeper:4")).toBeNull();
    expect(dynastyLineFor(shown, "sleeper:9")).toBeNull();
    expect(dynastyLineFor(null, "sleeper:1")).toBeNull();
  });

  it("is absent from a draft that is not dynasty", () => {
    let state = reduce(EMPTY_STATE, { kind: "status", status: { phase: "open" } });
    for (const message of demoMessages(demo())) state = reduce(state, { kind: "message", message });
    const advice = buildView(state, 7, NOW).advice;
    expect(advice.dynasty).toBeNull();
    expect(advice.best?.dynastyLine).toBeNull();
    expect(advice.others.every((row) => row.dynastyLine === null)).toBe(true);
  });
});

describe("Panel in a dynasty draft", () => {
  it("shows the startup banner and each option's age and seasons", () => {
    show(dynastyState("startup"));
    const banner = screen.getByLabelText("Dynasty draft");
    expect(within(banner).getByText("Dynasty startup")).toBeTruthy();
    expect(within(banner).getByText(NOT_CALIBRATED)).toBeTruthy();
    const card = screen.getByLabelText(/Best pick now|Plan for/);
    expect(within(card).getByText(/^Age \d+ · next 4 seasons/)).toBeTruthy();
    const table = screen.getByRole("table", { name: "Other options" });
    expect(within(table).getAllByText(/^Age \d+ · next 4 seasons/).length).toBeGreaterThan(5);
  });

  it("shows the banner and the players' lines in a dynasty auction", () => {
    const base = auctionState();
    const advice = {
      ...base.advice!,
      dynasty: view({
        players: [{ playerId: "sleeper:a1", age: 23.2, seasons: [200, 190, 180, 170] }],
      }),
    };
    show({ ...base, advice });
    expect(screen.getByLabelText("Dynasty draft")).toBeTruthy();
    expect(screen.getAllByText("Age 23 · next 4 seasons 200, 190, 180, 170").length).toBe(1);
  });

  it("says a rookie draft offers rookies only", () => {
    show(dynastyState("rookie"));
    expect(screen.getByText("Rookie draft · rookies only")).toBeTruthy();
  });
});
