import { cleanup, fireEvent, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { EMPTY_STATE, reduce, DraftStore, type DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { demoMessages } from "../src/demo/scenario";
import { LivePanel } from "../src/ui/LivePanel";
import { Panel, Pill, chanceLevel, type PanelProps } from "../src/ui/Panel";
import { NOW, auctionOption, auctionState, demo, demoState } from "./helpers";

afterEach(cleanup);

function show(state: DraftState, slot: number | null = 7, extra: Partial<PanelProps> = {}) {
  const handlers = {
    onChooseSlot: vi.fn(),
    onRetry: vi.fn(),
    onCollapse: vi.fn(),
    onOpenSettings: vi.fn(),
  };
  const result = render(<Panel view={buildView(state, slot, NOW)} {...handlers} {...extra} />);
  return { ...result, ...handlers };
}

/** A likely-pick chip by its whole text (the chance is in its own element). */
function chip(text: string) {
  return (_: string, element: Element | null): boolean =>
    element?.classList.contains("otc-chip") === true && element.textContent === text;
}

/** The cells of a player's row. */
const rowOf = (part: HTMLElement, name: string): HTMLElement[] =>
  within(within(part).getByText(name).closest<HTMLElement>("[role=row]")!).getAllByRole("cell");

describe("Panel", () => {
  it("shows the best pick, its reasons and the other options when on the clock", () => {
    show(demoState());
    expect(screen.getByText("You're on the clock")).toBeTruthy();
    expect(screen.getByLabelText("About 52 seconds left").textContent).toBe("0:52");
    const card = screen.getByLabelText("Best pick now");
    expect(within(card).getByText("Trey McBride")).toBeTruthy();
    expect(within(card).getByText("Starts at TE")).toBeTruthy();
    const table = screen.getByRole("table", { name: "Other options" });
    expect(within(table).getAllByRole("row")).toHaveLength(13); // a heading and twelve options
    expect(within(table).getByText("Kyren Williams")).toBeTruthy();
    expect(within(table).getByText("There at 4.06")).toBeTruthy();
    // Points behind the best carry a true minus sign, not a hyphen.
    expect(within(table).getByText("\u221211")).toBeTruthy();
    // On your own turn the best pick is marked as the one to take now.
    expect(card.getAttribute("data-mine")).toBe("true");
    expect(screen.getByText("Need QB, 2 RB, TE, 2 FLEX, K, DEF")).toBeTruthy();
    expect(screen.getByText("Live")).toBeTruthy();
  });

  it("shows more options when asked, until there are no more", () => {
    show(demoState());
    const rows = () =>
      within(screen.getByRole("table", { name: "Other options" })).getAllByRole("row").length;
    fireEvent.click(screen.getByText("Show more"));
    expect(rows()).toBe(30);
    expect(screen.queryByText("Show more")).toBeNull();
  });

  it("draws the best pick as shapes while the first advice is worked out", () => {
    const { container } = show({ ...demoState(), advice: null, noAdvice: null });
    expect(screen.getByText("You're on the clock")).toBeTruthy();
    expect(container.querySelector(".otc-shape-card")).toBeTruthy();
    expect(container.querySelector('.otc-shape[data-is="clock"]')).toBeNull(); // the real one shows
    expect(container.querySelector(".otc-spinner")).toBeNull();
  });

  it("switches between its three views", () => {
    show(demoState({ picksMade: 26 }));
    expect(screen.getByRole("tab", { name: "Advice" }).getAttribute("aria-selected")).toBe("true");
    // Not your turn yet: the plan is not marked as the pick to take now.
    expect(screen.getByLabelText("Plan for 3.07").getAttribute("data-mine")).toBe("false");
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    const odds = screen.getByRole("table", { name: "Chance each player is still available" });
    expect(within(odds).getByText("At 3.07")).toBeTruthy();
    expect(within(odds).getByText("At 4.06")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    expect(screen.getByText("4 teams pick before your next turn")).toBeTruthy();
    expect(screen.getByText("On the clock")).toBeTruthy();
    expect(screen.getByText(chip("Garrett Wilson 34%"))).toBeTruthy();
    expect(screen.getByText("Likely autopick")).toBeTruthy();
    expect(screen.getByText("After your next turn")).toBeTruthy();
  });

  it("counts each team's roster by position, muting one it lacks", () => {
    show(demoState({ picksMade: 26 }), 7, { initialTab: "opponents" });
    const rows = screen.getAllByRole("article");
    const counts = [...rows[0]!.querySelectorAll(".otc-opp-count")];
    expect(counts.slice(0, 4).map((one) => one.textContent.split(" ")[0])).toEqual([
      "QB",
      "RB",
      "WR",
      "TE",
    ]);
    for (const one of counts) {
      expect(one.getAttribute("data-none")).toBe(String(one.textContent.endsWith(" 0")));
    }
  });

  it("says a team with no picks has none yet", () => {
    show(demoState({ picksMade: 0 }), 7, { initialTab: "opponents" });
    expect(screen.getAllByText("No picks yet")).toHaveLength(11);
  });

  it("lists an opponent's habits from past drafts under their name", () => {
    const state = demoState();
    const first = buildView(state, 7, NOW).opponents.rows[0]!;
    const report = {
      ...state.report!,
      history: {
        managersTotal: 12,
        managersMatched: 1,
        draftsUsed: 1,
        otherLeagueDrafts: 0,
        seasons: ["2026"],
        notes: [],
        managers: [
          {
            managerId: first.managerId,
            matched: true,
            draftsUsed: 1,
            picksUsed: 15,
            weight: 0.3,
            styleProbabilities: [],
            habits: ["Takes a QB early: 1 of 1 past draft"],
          },
        ],
      },
    };
    show({ ...state, report });
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    const list = screen.getByRole("list", { name: `${first.name} in past drafts` });
    expect(within(list).getByText("Takes a QB early: 1 of 1 past draft")).toBeTruthy();
    expect(screen.getAllByRole("list", { name: / in past drafts$/ })).toHaveLength(1);
  });

  it("can start on a given view, and hides the column that says nothing", () => {
    show(demoState(), 7, { initialTab: "odds" });
    const odds = screen.getByRole("table", { name: "Chance each player is still available" });
    expect(within(odds).queryByText("At 3.07")).toBeNull();
    expect(within(odds).getAllByRole("columnheader")).toHaveLength(3);
  });

  it("asks which team is the person's, and passes the answer on", () => {
    const { onChooseSlot } = show(demoState(), null);
    expect(screen.getByText("Which team is yours?")).toBeTruthy();
    expect(screen.queryByRole("tablist")).toBeNull();
    fireEvent.click(screen.getByText("Blitz Brigade"));
    expect(onChooseSlot).toHaveBeenCalledWith(8);
  });

  it("says so when the remembered team is not in this draft", () => {
    show(demoState(), 40);
    expect(screen.getByText("There is no team 40 in this draft.")).toBeTruthy();
  });

  it("lets the person change team from the My team sheet, and not from the footer", () => {
    const { onChooseSlot } = show(demoState());
    expect(screen.queryByLabelText("Your team")).toBeNull();
    expect(screen.queryByRole("combobox")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    expect(screen.getByText("Following Your Team")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Not my team?" }));
    fireEvent.click(screen.getByRole("button", { name: /Gridiron Gurus/ }));
    expect(onChooseSlot).toHaveBeenCalledWith(2);
    // A way back from the list of teams.
    cleanup();
    show(demoState());
    fireEvent.click(screen.getByRole("button", { name: /My team:/ }));
    fireEvent.click(screen.getByRole("button", { name: "Not my team?" }));
    fireEvent.click(screen.getByRole("button", { name: "Back to my team" }));
    expect(screen.getByRole("button", { name: "Not my team?" })).toBeTruthy();
  });

  it("renders names as text, whatever they contain", () => {
    const state = demoState();
    const live = structuredClone(state.live!) as any;
    const evil = '<img src=x onerror="window.__pwned=1"><script>window.__pwned=1</script>';
    live.snapshot.context.managers[7].teamName = evil;
    live.snapshot.context.leagueName = evil;
    const advice = structuredClone(state.advice!) as any;
    advice.advice.advice.options[0].name = evil;
    advice.advice.advice.options[1].name = evil;
    const { container } = show({ ...state, live, advice }, 7, { initialTab: "opponents" });
    expect(container.querySelector("img")).toBeNull();
    expect(container.querySelector("script")).toBeNull();
    expect(container.textContent).toContain("<img src=x");
    fireEvent.click(screen.getByRole("tab", { name: "Advice" }));
    expect(container.querySelector("img")).toBeNull();
    expect((window as unknown as { __pwned?: number }).__pwned).toBeUndefined();
  });

  it("waits visibly before the first board, and offers help when the server can't be reached", () => {
    const connecting = show(
      reduce(EMPTY_STATE, { kind: "status", status: { phase: "connecting", attempt: 1 } }),
    );
    expect(screen.getByText("Connecting to the draft…").getAttribute("role")).toBe("status");
    expect(screen.queryByText("Try again")).toBeNull();
    // The clock, the tabs and the best pick are drawn as shapes, for the eye only.
    const shapes = connecting.container.querySelector(".otc-shapes");
    expect(shapes?.getAttribute("aria-hidden")).toBe("true");
    expect(shapes?.querySelector('[data-is="clock"]')).toBeTruthy();
    expect(shapes?.querySelector(".otc-shape-card")).toBeTruthy();
    connecting.unmount();
    const again = show(
      reduce(EMPTY_STATE, { kind: "status", status: { phase: "connecting", attempt: 3 } }),
    );
    expect(screen.getByText("Reconnecting to the draft…")).toBeTruthy();
    again.unmount();
    const offline = show(
      reduce(EMPTY_STATE, {
        kind: "status",
        status: { phase: "stopped", reason: "gaveUp", detail: "" },
      }),
    );
    const message = screen.getByText(
      "We couldn't connect after several tries. Check your internet, then try again.",
    );
    // The buttons sit with the message they answer, not at the far end of the panel.
    const empty = message.closest(".otc-empty")!;
    expect(within(empty as HTMLElement).getByText("Try again")).toBeTruthy();
    fireEvent.click(screen.getByText("Try again"));
    expect(offline.onRetry).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByText("Open settings"));
    expect(offline.onOpenSettings).toHaveBeenCalledTimes(1);
  });

  it("keeps the last board on screen when the connection drops, and says it may be behind", () => {
    const state = reduce(demoState(), {
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
      at: NOW,
    });
    const { onRetry, container } = show(state);
    const notice = container.querySelector(".otc-notice") as HTMLElement;
    expect(notice.textContent).toContain("Lost a moment ago. Trying again in 2 s");
    expect(notice.textContent).toContain("Check the draft room before you pick.");
    expect(screen.getByText("Trey McBride")).toBeTruthy();
    fireEvent.click(within(notice).getByText("Try now"));
    expect(onRetry).toHaveBeenCalled();
  });

  it("keeps the alert's own words steady while the count changes, so a screen reader says them once", () => {
    const waiting = { phase: "waiting", attempt: 1, retryInMs: 5000, why: "" } as const;
    const at = (seconds: number) =>
      show(reduce(demoState(), { kind: "status", status: waiting, at: NOW - seconds * 1000 }));
    const first = at(0);
    const alert = screen.getByRole("alert");
    expect(alert.textContent).toBe("Connection lost. Check the draft room before you pick.");
    const counting = first.container.querySelector('[aria-live="off"]') as HTMLElement;
    expect(counting.textContent).toBe("Lost a moment ago. Trying again in 5 s.");
    first.unmount();
    at(3);
    expect(screen.getByRole("alert").textContent).toBe(alert.textContent);
    expect(document.querySelector('[aria-live="off"]')?.textContent).toBe(
      "Lost 3 s ago. Trying again in 2 s.",
    );
    // Only one alert region, and the notice itself is not one.
    expect(screen.getAllByRole("alert")).toHaveLength(1);
  });

  it("says how old the advice is while the connection is down, and drops the on-the-clock look", () => {
    const state = reduce(demoState(), {
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
      at: NOW - 9_000,
    });
    show(state);
    const card = screen.getByLabelText("Best pick as of 9 s ago");
    expect(card.getAttribute("data-mine")).toBe("false");
    expect(screen.queryByText("Best pick now")).toBeNull();
  });

  it("offers 'Copy diagnostics' over a board only after 30 s of trouble, on its own line", () => {
    const waiting = { phase: "waiting", attempt: 3, retryInMs: 2000, why: "" } as const;
    const early = show(
      reduce(demoState(), { kind: "status", status: waiting, at: NOW - 29_000 }),
      7,
      {
        onCopyDiagnostics: () => Promise.resolve(true),
      },
    );
    expect(screen.queryByText("Copy diagnostics")).toBeNull();
    early.unmount();
    show(reduce(demoState(), { kind: "status", status: waiting, at: NOW - 30_000 }), 7, {
      onCopyDiagnostics: () => Promise.resolve(true),
    });
    const button = screen.getByText("Copy diagnostics");
    expect(button.closest(".otc-notice-extra")).not.toBeNull();
    expect(button.closest(".otc-notice")).not.toBeNull();
  });

  it("dims advice that is for an earlier board", () => {
    // A newer board (one version on, another team picking) than the advice is for.
    const [live] = demoMessages(demo({ picksMade: 29 }));
    const newer = structuredClone(live);
    (newer.snapshot as { version: number }).version += 1;
    const { container } = show(
      reduce(demoState({ picksMade: 29 }), { kind: "message", message: newer }),
    );
    expect(container.querySelector(".otc-body")?.getAttribute("data-stale")).toBe("true");
  });

  it("shows an auction's value sheet, what to nominate and each team's budget", () => {
    show(auctionState());
    const budget = screen.getByLabelText("Your budget");
    expect(within(budget).getByText("$100")).toBeTruthy();
    expect(budget.textContent).toMatch(/Anyone else can bid up to \$\d+\./);
    const table = screen.getByRole("table", { name: "Worth to you" });
    expect(within(table).getAllByRole("row")).toHaveLength(4); // a heading and three players
    const first = within(table).getAllByRole("row")[1]!;
    expect(within(first).getByText("Player a1")).toBeTruthy();
    expect(within(first).getByText("KC · likely a bargain")).toBeTruthy();
    expect(within(first).getByText("$60")).toBeTruthy(); // the most to bid
    expect(within(first).getByText("$48")).toBeTruthy(); // the likely price
    const nominate = screen.getByLabelText("Players to nominate");
    expect(nominate.textContent).toContain("Others should pay more for them");
    expect(
      rowOf(nominate, "Player a2")
        .map((cell) => cell.textContent)
        .slice(1),
    ).toEqual([
      "$35", // likely
      "$30", // worth
    ]);
    fireEvent.click(screen.getByRole("tab", { name: "Opponents" }));
    expect(screen.getAllByText("bids up to $128").length).toBeGreaterThan(0);
  });

  it("says what the room usually pays for a player when the server gave a range", () => {
    show(
      auctionState({ options: [{ ...auctionOption("a1", 60, 48), priceLow: 31, priceHigh: 77 }] }),
    );
    expect(screen.getByText("KC · likely a bargain · usually $31–77")).toBeTruthy();
  });

  it("never calls the others short of money while one of them can outbid the person", () => {
    show(auctionState({ nominate: [], maxBid: 2, othersMaxBid: 73 }));
    const nominate = screen.getByLabelText("Players to nominate");
    expect(nominate.textContent).not.toContain("short of money");
    expect(nominate.textContent).toContain(
      "Nobody left should cost the others much, so put up the player you want most.",
    );
  });

  it("with nothing to drain, suggests the players worth most to put up and buy", () => {
    show(auctionState({ nominate: [], othersMaxBid: 40 }));
    const nominate = screen.getByLabelText("Players to nominate");
    expect(within(nominate).getByText(/^The others are short of money/)).toBeTruthy();
    expect(
      rowOf(nominate, "Player a1")
        .map((cell) => cell.textContent)
        .slice(1),
    ).toEqual(["$48", "$60"]);
    // Listed by worth, but a player the room likely pays more for says so.
    expect(rowOf(nominate, "Player a1")[0]!.textContent).not.toContain("likely over your bid");
    expect(rowOf(nominate, "Player a2")[0]!.textContent).toContain("likely over your bid");
  });

  it("shows no nomination section when no player is worth anything to the team", () => {
    show(auctionState({ nominate: [], options: [auctionOption("a9", 0, 4)] }));
    expect(screen.queryByLabelText("Players to nominate")).toBeNull();
  });

  it("puts the player on the block first, with how high to go", () => {
    const block = { playerId: "a1", bid: 10, bidderSlot: 7, nominatorSlot: 3, endsAt: NOW + 8_000 };
    show({ ...auctionState(), block: { block: { ...block, bidderSlot: 3 }, at: 1 } });
    const card = screen.getByLabelText("On the block");
    expect(card.getAttribute("data-verdict")).toBe("bid");
    expect(within(card).getByText("Player a1")).toBeTruthy();
    expect(card.textContent).toContain("KC$10 high bid by ");
    expect(within(card).getByText("Bid up to $60")).toBeTruthy();
    expect(within(card).getByText("Worth $60 to you · likely to go for $48")).toBeTruthy();
    const left = within(card).getByLabelText("About 8 seconds left");
    expect(left.textContent).toBe("0:08 left");
    expect(left.getAttribute("data-low")).toBe("true");
    // Above the budget card: the first thing on the sheet.
    const budget = screen.getByLabelText("Your budget");
    expect(card.compareDocumentPosition(budget) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    cleanup();
    show({
      ...auctionState(),
      block: { block: { ...block, playerId: "zz", endsAt: null }, at: 1 },
    });
    const unlisted = screen.getByLabelText("On the block");
    expect(unlisted.getAttribute("data-verdict")).toBe("lead");
    expect(within(unlisted).getByText("A player not on our list")).toBeTruthy();
    expect(within(unlisted).getByText("You lead at $10")).toBeTruthy();
    expect(within(unlisted).queryByLabelText(/seconds left/)).toBeNull();
    cleanup();
    show(auctionState());
    expect(screen.queryByLabelText("On the block")).toBeNull();
  });

  it("marks a player who will likely sell above the most to bid: let him go", () => {
    show(auctionState());
    const rows = within(screen.getByRole("table", { name: "Worth to you" })).getAllByRole("row");
    const a2 = rows[2]!;
    expect(within(a2).getByText("let go: likely over $30")).toBeTruthy();
    expect(a2.getAttribute("data-letgo")).toBe("true");
    expect(rows[1]!.getAttribute("data-letgo")).toBe("false");
    // A player whose worth the budget caps, but who still sells below it, is not let go.
    cleanup();
    show(auctionState({ options: [auctionOption("a4", 60, 20, 40)] }));
    const capped = within(screen.getByRole("table", { name: "Worth to you" })).getAllByRole(
      "row",
    )[1]!;
    expect(capped.getAttribute("data-letgo")).toBe("false");
    expect(within(capped).getByText(/worth \$60, more than you can bid/)).toBeTruthy();
  });

  it("says it is updating while the advice is from before the latest pick", () => {
    const state = demoState({ picksMade: 29 });
    show(state);
    expect(screen.queryByText("Updating for the latest pick…")).toBeNull();
    const live = structuredClone(state.live!) as any;
    live.snapshot.version = (live.snapshot.version as number) + 1;
    cleanup();
    show({ ...state, live });
    expect(screen.getByText("Updating for the latest pick…")).toBeTruthy();
  });

  it("has no who-lasts tab in an auction, and shows advice for a remembered one", () => {
    show(auctionState(), 7, { initialTab: "odds" });
    const tabs = screen.getAllByRole("tab").map((tab) => tab.textContent);
    expect(tabs).toEqual(["Advice", "Opponents"]);
    expect(screen.getByRole("tab", { name: "Advice" }).getAttribute("aria-selected")).toBe("true");
    expect(screen.getByLabelText("Your budget")).toBeTruthy();
  });

  it("shows the server's reason when there is no advice or no prediction", () => {
    let state = demoState();
    state = reduce(state, {
      kind: "message",
      message: { type: "adviceUnavailable", detail: "advice is not set up on this server" },
    });
    state = reduce(state, {
      kind: "message",
      message: { type: "unavailable", detail: "this draft is an auction" },
    });
    show(state);
    expect(screen.getByText("advice is not set up on this server")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Who lasts" }));
    expect(screen.getByText("this draft is an auction")).toBeTruthy();
  });

  it("shows advice without odds as a plain list", () => {
    const state = demoState();
    const advice = structuredClone(state.advice!) as any;
    advice.noOddsBecause = "the server has no models";
    for (const option of advice.advice.advice.options) option.stays = null;
    advice.advice.advice.options[1].behindBest = null;
    show({ ...state, advice });
    const table = screen.getByRole("table", { name: "Other options" });
    expect(within(table).getAllByRole("columnheader")).toHaveLength(2);
    expect(
      screen.getByText("Ranked by today's value only: the server has no models."),
    ).toBeTruthy();
  });

  it("works without the optional buttons", () => {
    render(
      <Panel
        view={buildView(demoState(), 7, NOW)}
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
      />,
    );
    expect(screen.queryByLabelText("Collapse panel")).toBeNull();
    expect(screen.queryByLabelText("Settings")).toBeNull();
  });

  it("has buttons to fold it away and to open the settings", () => {
    const { onCollapse, onOpenSettings } = show(demoState());
    fireEvent.click(screen.getByLabelText("Collapse panel"));
    fireEvent.click(screen.getByLabelText("Settings"));
    expect(onCollapse).toHaveBeenCalledTimes(1);
    expect(onOpenSettings).toHaveBeenCalledTimes(1);
  });

  it("colours a chance by how likely it is", () => {
    expect([0, 0.24, 0.25, 0.59, 0.6, 1].map(chanceLevel)).toEqual([
      "low",
      "low",
      "mid",
      "mid",
      "high",
      "high",
    ]);
  });
});

describe("Pill", () => {
  it("says whose turn it is and opens the panel", () => {
    const onExpand = vi.fn();
    render(<Pill view={buildView(demoState(), 7, NOW)} onExpand={onExpand} />);
    fireEvent.click(
      screen.getByRole("button", { name: "Handcuff: You're up: Trey McBride. Open panel" }),
    );
    expect(onExpand).toHaveBeenCalled();
    cleanup();
    render(<Pill view={buildView(EMPTY_STATE, 7, NOW)} onExpand={onExpand} />);
    expect(screen.getByRole("button").textContent).toBe("Not connected");
  });

  it("does not show a turn from a board that has stopped updating", () => {
    const pill = (state: DraftState) => {
      cleanup();
      render(<Pill view={buildView(state, 7, NOW)} onExpand={() => undefined} />);
      return screen.getByRole("button");
    };
    const lost = pill({
      ...demoState(),
      connection: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
    });
    expect(lost.textContent).toBe("Reconnecting");
    expect(lost.getAttribute("data-mode")).toBe("");
    const state = demoState();
    const snapshot = { ...state.live!.snapshot, stale: true };
    expect(pill({ ...state, live: { ...state.live!, snapshot } }).textContent).toBe(
      "Board may be behind",
    );
  });
});

describe("LivePanel", () => {
  it("follows the store, counts the clock down, and stops when it is removed", () => {
    vi.useFakeTimers();
    try {
      let now = NOW;
      const store = new DraftStore();
      const onCollapse = vi.fn();
      const view = render(
        <LivePanel
          store={store}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onCollapse={onCollapse}
          onOpenSettings={() => undefined}
          initialTab="advice"
        />,
      );
      expect(screen.getByText("Connecting to the draft…")).toBeTruthy();
      for (const message of demoMessages(demo())) store.dispatch({ kind: "message", message });
      vi.advanceTimersByTime(0);
      view.rerender(
        <LivePanel
          store={store}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onCollapse={onCollapse}
        />,
      );
      expect(screen.getByText("0:52")).toBeTruthy();
      now += 2000;
      vi.advanceTimersByTime(1000);
      view.rerender(
        <LivePanel
          store={store}
          slot={7}
          now={() => now}
          onChooseSlot={() => undefined}
          onRetry={() => undefined}
          onCollapse={onCollapse}
        />,
      );
      expect(screen.getByText("0:50")).toBeTruthy();
      fireEvent.click(screen.getByLabelText("Collapse panel"));
      expect(onCollapse).toHaveBeenCalledWith(true);
      view.unmount();
      // (The renderer's own one-off timers run out; an interval left behind would not.)
      vi.advanceTimersByTime(5_000);
      expect(vi.getTimerCount()).toBe(0);
    } finally {
      vi.useRealTimers();
    }
  });

  it("folded away, it is a pill that opens again", () => {
    const store = new DraftStore();
    const onCollapse = vi.fn();
    render(
      <LivePanel
        store={store}
        slot={7}
        collapsed
        onChooseSlot={() => undefined}
        onRetry={() => undefined}
        onCollapse={onCollapse}
      />,
    );
    expect(screen.queryByTestId("otc-panel")).toBeNull();
    fireEvent.click(screen.getByRole("button"));
    expect(onCollapse).toHaveBeenCalledWith(false);
  });
});

describe("Panel: research and the picks before yours", () => {
  function withFindings(summary: string, links: string[]): DraftState {
    const state = demoState();
    const advice = structuredClone(state.advice)!;
    const options = advice.advice.advice.options as any[];
    options[0].findings = [
      {
        criterion: "injury_risk",
        summary,
        confidence: 0.8,
        pointsChange: 0,
        games: 14,
        links,
      },
    ];
    return { ...state, advice };
  }

  it("shows the best pick's findings as text, with only web links, opening safely", () => {
    show(
      withFindings("<img src=x onerror=alert(1)><b>Hamstring</b>", [
        "javascript:alert(1)",
        "https://www.example.com/report",
      ]),
    );
    const card = screen.getByLabelText("Best pick now");
    // Folded, under a line that names what the research looked at.
    const fold = card.querySelector("details")!;
    expect(fold.open).toBe(false);
    expect(fold.querySelector("summary")?.textContent).toBe("Research: Injury risk");
    const research = within(card).getByRole("list", { name: "Research" });
    expect(within(research).getByText("Injury risk")).toBeTruthy();
    expect(within(research).getByText("about 14 of 17 games")).toBeTruthy();
    expect(within(research).getByText("well supported")).toBeTruthy();
    // The summary is shown as the characters it is made of, never as markup.
    expect(within(research).getByText("<img src=x onerror=alert(1)><b>Hamstring</b>")).toBeTruthy();
    expect(card.querySelector("img")).toBeNull();
    expect([...card.querySelectorAll("b")].map((b) => b.textContent)).not.toContain("Hamstring");
    const links = within(research).getAllByRole("link");
    expect(links).toHaveLength(1);
    expect(links[0]?.getAttribute("href")).toBe("https://www.example.com/report");
    expect(links[0]?.textContent).toBe("example.com");
    expect(links[0]?.getAttribute("target")).toBe("_blank");
    expect(links[0]?.getAttribute("rel")).toBe("noopener noreferrer nofollow");
  });

  it("folds the other options' findings away until asked for", () => {
    show(demoState());
    const table = screen.getByRole("table", { name: "Other options" });
    const folded = within(table).getByText("Research (2)");
    expect(folded.closest("details")?.open).toBe(false);
    expect(within(table).getAllByText("Research (2)")).toHaveLength(1);
  });

  it("shows no research section when there are no findings", () => {
    const state = demoState();
    const advice = structuredClone(state.advice)!;
    for (const option of advice.advice.advice.options as any[]) option.findings = [];
    show({ ...state, advice });
    expect(screen.queryByRole("list", { name: "Research" })).toBeNull();
    expect(screen.queryByText(/^Research \(/)).toBeNull();
  });

  it("shows each team's picks before yours on that team's own card, once", () => {
    show(demoState({ picksMade: 26 }), 7, { initialTab: "opponents" });
    // One list of teams: no second list of the same picks above it.
    expect(screen.queryByRole("region", { name: "Picks before yours" })).toBeNull();
    expect(screen.getAllByRole("article", { name: "Sunday Scaries" })).toHaveLength(1);
    const card = screen.getByRole("article", { name: "Sunday Scaries" });
    expect(within(card).getByText("picks 3.03")).toBeTruthy();
    const likely = within(card).getByText(chip("Garrett Wilson 34%"));
    expect(likely.getAttribute("title")).toBe("WR · NYJ");
    const audibles = screen.getByRole("article", { name: "The Audibles" });
    expect(within(audibles).getAllByText(/\d+%$/).length).toBeGreaterThan(0);
    // A team picking after your turn has no likely picks on its card.
    const later = screen.getAllByRole("article").at(-1)!;
    expect(later.querySelector(".otc-chip")).toBeNull();
  });

  it("shows both picks on the card of a team that picks twice before yours", () => {
    // Right after your own snake pick (3.07), slots 8-12 pick at the end of round 3
    // and again at the start of round 4, before your 4.06.
    const state = demoState({ picksMade: 31 });
    show(state, 7, { initialTab: "opponents" });
    const upcoming = buildView(state, 7, NOW).opponents.upcoming;
    expect(upcoming.length).toBeGreaterThan(new Set(upcoming.map((p) => p.managerId)).size);
    const cards = screen.getAllByRole("article");
    const names = cards.map((card) => card.getAttribute("aria-label"));
    expect(new Set(names).size).toBe(names.length); // one card per team
    const twice = cards.find((card) => within(card).queryByText("At 3.08") !== null)!;
    expect(within(twice).getByText("At 4.05")).toBeTruthy();
    expect(twice.querySelectorAll(".otc-opp-likely")).toHaveLength(2);
    // Every pick before yours is shown once, on its own team's card.
    expect(document.querySelectorAll(".otc-opp-likely")).toHaveLength(upcoming.length);
    for (const card of cards) {
      const name = card.getAttribute("aria-label");
      const mine = upcoming.filter((pick) => pick.team === name).length;
      expect(card.querySelectorAll(".otc-opp-likely")).toHaveLength(mine);
    }
  });

  it("has no such list on your own turn", () => {
    show(demoState(), 7, { initialTab: "opponents" });
    expect(screen.queryByRole("region", { name: "Picks before yours" })).toBeNull();
  });
});

describe("Panel: keyboard and screen readers", () => {
  it("moves between tabs with the arrow keys, Home and End, as a tab list does", () => {
    show(demoState());
    const tabs = screen.getAllByRole("tab");
    expect(tabs.map((tab) => tab.getAttribute("tabindex"))).toEqual(["0", "-1", "-1"]);
    const panel = screen.getByRole("tabpanel");
    expect(tabs[0]!.getAttribute("aria-controls")).toBe(panel.id);
    expect(panel.getAttribute("aria-labelledby")).toBe(tabs[0]!.id);
    fireEvent.keyDown(tabs[0]!, { key: "ArrowRight" });
    let now = screen.getAllByRole("tab");
    expect(now[1]!.getAttribute("aria-selected")).toBe("true");
    expect(document.activeElement).toBe(now[1]);
    expect(screen.getByRole("tabpanel").getAttribute("aria-labelledby")).toBe(now[1]!.id);
    fireEvent.keyDown(now[1]!, { key: "End" });
    now = screen.getAllByRole("tab");
    expect(now[2]!.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(now[2]!, { key: "ArrowRight" });
    expect(screen.getAllByRole("tab")[0]!.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(screen.getAllByRole("tab")[0]!, { key: "ArrowLeft" });
    expect(screen.getAllByRole("tab")[2]!.getAttribute("aria-selected")).toBe("true");
    fireEvent.keyDown(screen.getAllByRole("tab")[2]!, { key: "Home" });
    expect(screen.getAllByRole("tab")[0]!.getAttribute("aria-selected")).toBe("true");
    // Other keys leave the choice alone.
    fireEvent.keyDown(screen.getAllByRole("tab")[0]!, { key: "a" });
    expect(screen.getAllByRole("tab")[0]!.getAttribute("aria-selected")).toBe("true");
  });

  it("reads each chance out as text, and lets a keyboard reach the scrolling body", () => {
    show(demoState());
    const table = screen.getByRole("table", { name: "Other options" });
    // No rank is drawn or read: the numbers skipped where rows were folded away.
    expect(within(table).queryByText("Rank")).toBeNull();
    expect(within(table).getAllByText(/^There at 4\.06: \d+%$/).length).toBeGreaterThan(3);
    expect(screen.getByRole("tabpanel").getAttribute("tabindex")).toBe("0");
    expect(screen.getByRole("timer").getAttribute("aria-label")).toBe("About 52 seconds left");
    // The panel is one named region, not a second banner on the draft page.
    expect(screen.getByRole("region", { name: "Handcuff" })).toBeTruthy();
  });
});

describe("Panel: the My team sheet", () => {
  const footer = (): HTMLElement => screen.getByRole("button", { name: /My team:/ });
  const props = { onChooseSlot: vi.fn(), onRetry: vi.fn() };

  it("shows how full the team is and what it needs, in a button instead of a dropdown", () => {
    show(demoState({ picksMade: 26 }));
    expect(footer().textContent).toContain("My team: 2 of 15");
    expect(footer().textContent).toContain("Need QB, 2 RB, TE, 2 FLEX, K, DEF");
    expect(footer().getAttribute("aria-expanded")).toBe("false");
    expect(screen.queryByRole("combobox")).toBeNull();
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
  });

  it("says 'Lineup filled' once every starting slot has a player", () => {
    const state = demoState({ picksMade: 26 });
    const live = structuredClone(state.live!) as any;
    const mine = live.snapshot.teams.find((t: any) => t.managerId === "m7");
    mine.openSlots = { BN: 3 };
    show({ ...state, live });
    expect(footer().textContent).toContain("Lineup filled");
  });

  it("opens over the body, with the clock still above it, and closes with its button", () => {
    show(demoState({ picksMade: 26 }));
    fireEvent.click(footer());
    const sheet = screen.getByRole("region", { name: "My team" });
    expect(footer().getAttribute("aria-expanded")).toBe("true");
    expect(within(sheet).getByRole("heading", { name: "My team: 2 of 15" })).toBeTruthy();
    expect(within(sheet).getByText("Following Your Team")).toBeTruthy();
    // The clock stays; the tabs' body is out of the way (and out of the accessibility tree).
    expect(screen.getByText(/You're up in|You're up next/)).toBeTruthy();
    expect(screen.queryByRole("tabpanel")).toBeNull();
    // Each starting slot, with the player in it or "open".
    expect(within(sheet).getAllByText("open").length).toBeGreaterThan(5);
    fireEvent.click(within(sheet).getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
    expect(screen.getByRole("tabpanel")).toBeTruthy();
  });

  it("puts focus on the sheet when it opens and back on the footer when it closes", () => {
    show(demoState({ picksMade: 26 }));
    fireEvent.click(footer());
    const sheet = screen.getByRole("region", { name: "My team" });
    expect(document.activeElement).toBe(sheet);
    fireEvent.keyDown(sheet, { key: "Escape" });
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
    expect(document.activeElement).toBe(footer());
    // The footer itself closes it too.
    fireEvent.click(footer());
    fireEvent.click(footer());
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
    // Escape does nothing when it is shut.
    fireEvent.keyDown(footer(), { key: "Escape" });
  });

  it("closes by itself when the person's turn starts", () => {
    const waiting = buildView(demoState({ picksMade: 29 }), 7, NOW);
    const mine = buildView(demoState({ picksMade: 30 }), 7, NOW);
    const { rerender } = render(<Panel view={waiting} {...props} />);
    fireEvent.click(footer());
    expect(screen.getByRole("region", { name: "My team" })).toBeTruthy();
    rerender(<Panel view={mine} {...props} />);
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
    expect(screen.getByText("You're on the clock")).toBeTruthy();
  });

  it("keeps the connection warning in view above the sheet", () => {
    const state = reduce(demoState({ picksMade: 26 }), {
      kind: "status",
      status: { phase: "waiting", attempt: 1, retryInMs: 2000, why: "" },
      at: NOW,
    });
    show(state);
    fireEvent.click(footer());
    expect(screen.getByRole("alert").textContent).toContain("Connection lost");
  });

  it("shows the players by position, with the server's open slots above them, when they differ", () => {
    const state = demoState({ picksMade: 26 });
    const live = structuredClone(state.live!) as any;
    const mine = live.snapshot.teams.find((t: any) => t.managerId === "m7");
    mine.openSlots = { QB: 3 };
    show({ ...state, live });
    fireEvent.click(footer());
    const sheet = screen.getByRole("region", { name: "My team" });
    expect(within(sheet).getByText(/Open starting slots: 3 QB\./)).toBeTruthy();
    expect(within(sheet).getByRole("list", { name: "Players" })).toBeTruthy();
    expect(within(sheet).queryByText("open")).toBeNull();
  });

  it("goes through the team list and back, and the choice still reaches the page", () => {
    const { onChooseSlot } = show(demoState({ picksMade: 26 }));
    fireEvent.click(footer());
    fireEvent.click(screen.getByRole("button", { name: "Not my team?" }));
    expect(screen.getByRole("button", { name: "Back to my team" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: /Sunday Scaries/ }));
    expect(onChooseSlot).toHaveBeenCalledWith(3);
  });

  it("starts closed again when another team is chosen", () => {
    const state = demoState({ picksMade: 26 });
    const { rerender } = render(<Panel view={buildView(state, 7, NOW)} {...props} />);
    fireEvent.click(footer());
    rerender(<Panel view={buildView(EMPTY_STATE, null, NOW)} {...props} />);
    rerender(<Panel view={buildView(state, 3, NOW)} {...props} />);
    expect(screen.queryByRole("region", { name: "My team" })).toBeNull();
  });
});
