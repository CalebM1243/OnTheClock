/** The button under the practice panel that takes the player the panel advises. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { buildView } from "../src/core/view";
import { bareId } from "../src/core/player-id";
import { AdvisedButton, advisedPlayer } from "../src/practice/Advised";
import type { Client, PracticeState } from "../src/practice/load";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const DRAFT = `practice-${"ab12".repeat(8)}`;

function practice(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: DRAFT,
    slot: 7,
    teams: 12,
    picksMade: 30,
    totalPicks: 192,
    complete: false,
    yourTurn: true,
    clock: { pickNo: 31, round: 3, roundPick: 7 },
    clockTeam: "You",
    notes: [],
    mine: [],
    recent: [],
    auction: null,
    byHand: false,
    entered: [],
    canUndo: false,
    ...extra,
  } as PracticeState;
}

function auctionPractice(phase: "nominate" | "bid" = "nominate"): PracticeState {
  return practice({
    clock: null,
    auction: {
      budget: 200,
      budgetLeft: 112,
      maxBid: 100,
      spotsLeft: 13,
      phase,
      block: null,
      lastSale: null,
    },
  });
}

const snakeView = () => buildView(demoState({ picksMade: 30 }), 7, NOW);
const auctionView = () => buildView(auctionState(), 7, NOW);

function client(): { api: Client; fetch: ReturnType<typeof vi.fn> } {
  const fetch = vi.fn(() => Promise.resolve({ status: 200, json: () => Promise.resolve({}) }));
  return {
    api: { fetch: fetch, baseUrl: "https://otc.example", token: "k" },
    fetch,
  };
}

describe("the advised player", () => {
  it("drops the key's prefix", () => {
    expect(bareId("sleeper:4046")).toBe("4046");
    expect(bareId("4046")).toBe("4046");
  });

  it("is the panel's best pick, on the person's turn only", () => {
    const view = snakeView();
    const best = view.advice.best!;
    expect(advisedPlayer(view, practice(), 30)).toMatchObject({
      playerId: bareId(best.playerId),
      name: best.name,
    });
    expect(advisedPlayer(view, practice({ yourTurn: false }), 30)).toBeNull();
    expect(advisedPlayer(view, practice({ complete: true }), 30)).toBeNull();
  });

  it("is the first player to put up in an auction, paying up to what he is worth", () => {
    const advised = advisedPlayer(auctionView(), auctionPractice(), 30);
    expect(advised).toEqual({ playerId: "a2", name: "Player a2", most: 30 });
    expect(advisedPlayer(auctionView(), auctionPractice("bid"), 30)).toBeNull();
  });

  it("waits for the panel to hear of the latest pick", () => {
    const view = snakeView();
    // The page is at 41 picks and says it is your turn again; the panel is at 30.
    expect(advisedPlayer(view, practice({ picksMade: 41 }), 30)).toBeNull();
    expect(advisedPlayer(view, practice(), null)).toBeNull();
    expect(advisedPlayer(auctionView(), auctionPractice(), 29)).toBeNull();
  });

  it("waits for advice that is for the board shown", () => {
    const state = demoState({ picksMade: 30 });
    const old = {
      ...state,
      advice: { ...state.advice!, advice: { ...state.advice!.advice, engineVersion: 1 } },
    };
    const view = buildView(old, 7, NOW);
    expect(view.advice.fresh).toBe(false);
    expect(advisedPlayer(view, practice(), 30)).toBeNull();
  });

  it("waits while the whole-draft check may still change the first choice", () => {
    const view = snakeView();
    const checking = { ...view, advice: { ...view.advice, checking: true } };
    expect(advisedPlayer(checking, practice(), 30)).toBeNull();
    expect(advisedPlayer(view, practice(), 30)).not.toBeNull();
  });

  it("never offers more than the person may bid", () => {
    const view = buildView(auctionState({ maxBid: 20 }), 7, NOW);
    const draft = auctionPractice();
    const capped = { ...draft, auction: { ...draft.auction!, maxBid: 20 } };
    expect(advisedPlayer(view, capped, 30)?.most).toBe(20);
  });
});

describe("the button", () => {
  it("says who it takes and sends that pick", () => {
    const view = snakeView();
    const { api, fetch } = client();
    const send = vi.fn();
    render(
      <AdvisedButton
        api={api}
        draft={practice()}
        view={view}
        boardPicks={30}
        busy={false}
        onSend={send}
      />,
    );
    const button = screen.getByRole("button", { name: `Draft ${view.advice.best!.name}` });
    fireEvent.click(button);
    expect(send).toHaveBeenCalledTimes(1);
    void send.mock.calls[0]![0]();
    expect(fetch).toHaveBeenCalledTimes(1);
    expect(String((fetch.mock.calls[0] as unknown[])[0])).toContain("/pick");
  });

  it("is off while a pick is being sent, and keeps the keyboard's place", () => {
    const { api } = client();
    const send = vi.fn();
    render(
      <AdvisedButton
        api={api}
        draft={practice()}
        view={snakeView()}
        boardPicks={30}
        busy
        onSend={send}
      />,
    );
    const button = screen.getByRole<HTMLButtonElement>("button");
    expect(button.getAttribute("aria-disabled")).toBe("true");
    expect(button.disabled).toBe(false);
    fireEvent.click(button);
    expect(send).not.toHaveBeenCalled();
  });

  it("is not there when it is not the person's turn", () => {
    const { api } = client();
    render(
      <AdvisedButton
        api={api}
        draft={practice({ yourTurn: false })}
        view={snakeView()}
        boardPicks={30}
        busy={false}
        onSend={vi.fn()}
      />,
    );
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("puts up the advised player in an auction", () => {
    const { api, fetch } = client();
    const send = vi.fn();
    render(
      <AdvisedButton
        api={api}
        draft={auctionPractice()}
        view={auctionView()}
        boardPicks={30}
        busy={false}
        onSend={send}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Put up Player a2" }));
    void send.mock.calls[0]![0]();
    expect(String((fetch.mock.calls[0] as unknown[])[0])).toContain("/nominate");
    const init = (fetch.mock.calls[0] as unknown[])[1] as { body?: string };
    expect(JSON.parse(init.body ?? "{}")).toEqual({ playerId: "a2", maxBid: 30 });
  });
});
