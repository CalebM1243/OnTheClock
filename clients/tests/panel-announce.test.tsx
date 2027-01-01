/** Blind and keyboard users on a draft: the one message line is there folded or open, says
 * the turn once, and the panel keeps its keyboard place when it folds, grows or closes. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { useState } from "preact/hooks";
import { afterEach, describe, expect, it } from "vitest";

import { DraftStore, EMPTY_STATE, reduce } from "../src/core/state";
import { buildView, type PanelView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel } from "../src/ui/LivePanel";
import { spokenLine } from "../src/ui/spoken";
import { NOW, demo, demoState } from "./helpers";

afterEach(cleanup);

/** A store holding the demo draft after `picksMade` picks. */
function storeAt(picksMade: number): DraftStore {
  const store = new DraftStore();
  store.dispatch({ kind: "status", status: { phase: "open" } });
  advance(store, picksMade);
  return store;
}

/** The next moment of the same draft arrives. */
function advance(store: DraftStore, picksMade: number): void {
  for (const message of demoMessages(demo({ picksMade }))) {
    store.dispatch({ kind: "message", message });
  }
}

const line = (): HTMLElement => screen.getByTestId("otc-live");

/** A panel whose fold the test controls the way the extension does. */
function Folding(props: { readonly store: DraftStore; readonly startFolded: boolean }) {
  const [folded, setFolded] = useState(props.startFolded);
  return (
    <LivePanel
      store={props.store}
      slot={7}
      now={() => NOW}
      collapsed={folded}
      onCollapse={setFolded}
      onChooseSlot={() => undefined}
      onRetry={() => undefined}
    />
  );
}

describe("the message line", () => {
  it("says how far off the turn is, then the turn and the best pick, folded", async () => {
    const store = storeAt(20);
    render(<Folding store={store} startFolded />);
    const before = line();
    expect(before.getAttribute("role")).toBe("status");
    expect(before.textContent).toMatch(/^You're up (next|in \d+ picks)$/);
    advance(store, 30);
    await waitFor(() => expect(line().textContent).toMatch(/^You're on the clock/));
    // The same element all along: it is never born with its text.
    expect(line()).toBe(before);
    expect(line().textContent).toMatch(/^You're on the clock\. Best pick: \S/);
    expect(line().textContent).not.toMatch(/\d:\d\d/); // no seconds
  });

  it("stays the same element through unfolding and folding again", async () => {
    render(<Folding store={storeAt(30)} startFolded />);
    const first = line();
    fireEvent.click(screen.getByRole("button", { name: /Open panel/ }));
    const fold = await screen.findByRole("button", { name: "Collapse panel" });
    expect(line()).toBe(first);
    fireEvent.click(fold);
    await screen.findByRole("button", { name: /Open panel/ });
    expect(line()).toBe(first);
    expect(screen.getAllByTestId("otc-live")).toHaveLength(1);
  });

  it.each([
    ["preDraft", "Draft hasn't started"],
    ["paused", "Draft paused"],
    ["complete", "Draft complete"],
    ["noPicksLeft", "You have no picks left"],
    ["noOrder", "Draft paused"],
  ] as const)("still says a %s clock's words", (mode, headline) => {
    const view = buildView(demoState({ picksMade: 20 }), 7, NOW);
    const clock = { mode, headline, sub: "", secondsLeft: null };
    expect(spokenLine({ ...view, clock })).toBe(headline);
  });

  it("does not say who else is picking or nominating", () => {
    const view = buildView(demoState({ picksMade: 20 }), 7, NOW);
    for (const [mode, headline] of [
      ["waiting", "Ann is picking"],
      ["noOrder", "Ann is nominating"],
    ] as const) {
      const clock = { mode, headline, sub: "", secondsLeft: null };
      expect(spokenLine({ ...view, clock })).toBe("");
    }
  });

  it("says the turn exactly once when the panel is open", () => {
    render(<Folding store={storeAt(30)} startFolded={false} />);
    const heard = screen
      .getAllByRole("status")
      .filter((one) => one.textContent?.includes("You're on the clock"));
    expect(heard).toHaveLength(1);
    expect(heard[0]).toBe(line());
    expect(screen.getAllByText("You're on the clock").length).toBeGreaterThan(0);
  });

  it("names the player who went and the best one now", () => {
    const view = buildView(demoState({ picksMade: 20 }), 7, NOW);
    const said = spokenLine({
      ...view,
      advice: {
        ...view.advice,
        goneName: "Drake Maye",
        listed: [{ name: "Trey McBride" }] as unknown as PanelView["advice"]["listed"],
        plan: { rows: [] } as unknown as PanelView["advice"]["plan"],
      },
    });
    expect(said).toMatch(/Drake Maye is gone\. Best pick now: Trey McBride$/);
    const bare = spokenLine({
      ...view,
      advice: { ...view.advice, goneName: "Drake Maye", plan: null },
    });
    expect(bare).toMatch(/Drake Maye is gone$/);
  });

  it("is empty before there is a clock", () => {
    expect(spokenLine(buildView(EMPTY_STATE, 7, NOW))).toBe("");
    expect(reduce(EMPTY_STATE, { kind: "reset" })).toBe(EMPTY_STATE);
  });
});

describe("focus", () => {
  it("goes to the pill when folded and back to the fold button when unfolded", async () => {
    render(<Folding store={storeAt(20)} startFolded={false} />);
    const fold = screen.getByRole("button", { name: "Collapse panel" });
    fold.focus();
    fireEvent.click(fold);
    const pill = await screen.findByRole("button", { name: /Open panel/ });
    await waitFor(() => expect(document.activeElement).toBe(pill));
    fireEvent.click(pill);
    const again = await screen.findByRole("button", { name: "Collapse panel" });
    await waitFor(() => expect(document.activeElement).toBe(again));
  });

  it("is not taken from the draft room when a turn starts, folded or open", async () => {
    for (const startFolded of [true, false]) {
      const store = storeAt(20);
      const theirs = document.createElement("input");
      document.body.append(theirs);
      render(<Folding store={store} startFolded={startFolded} />);
      theirs.focus();
      advance(store, 30);
      await waitFor(() => expect(line().textContent).toMatch(/^You're on the clock/));
      expect(document.activeElement).toBe(theirs);
      theirs.remove();
      cleanup();
    }
  });

  it("goes to the first row that Show more added", () => {
    render(<Folding store={storeAt(30)} startFolded={false} />);
    const table = screen.getByRole("table", { name: "Other options" });
    const before = table.querySelectorAll(".otc-row").length;
    const button = screen.getByText("Show more");
    button.focus();
    fireEvent.click(button);
    const rows = table.querySelectorAll(".otc-row");
    expect(rows.length).toBeGreaterThan(before);
    expect(document.activeElement).toBe(rows[before]);
    expect(screen.queryByText("Show more")).toBeNull(); // the button is gone: focus is not
  });

  it("moves to the clock heading when My team closes itself as the turn starts", async () => {
    const store = storeAt(20);
    render(<Folding store={store} startFolded={false} />);
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    const sheet = await screen.findByRole("region", { name: "My team" });
    expect(sheet.contains(document.activeElement)).toBe(true);
    advance(store, 30);
    await waitFor(() => expect(screen.queryByRole("region", { name: "My team" })).toBeNull());
    expect(document.activeElement).toBe(document.querySelector(".otc-clock-head"));
  });

  it("leaves focus alone when My team closes by itself with focus elsewhere", async () => {
    const store = storeAt(20);
    const theirs = document.createElement("input");
    document.body.append(theirs);
    render(<Folding store={store} startFolded={false} />);
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    await screen.findByRole("region", { name: "My team" });
    theirs.focus();
    advance(store, 30);
    await waitFor(() => expect(screen.queryByRole("region", { name: "My team" })).toBeNull());
    expect(document.activeElement).toBe(theirs);
    theirs.remove();
  });
});
