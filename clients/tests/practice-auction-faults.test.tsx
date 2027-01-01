import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import type { ChannelOptions } from "../src/core/channel";
import type { TextStore } from "../src/dashboard/remembered";
import type { PracticeFetch, PracticeState } from "../src/practice/load";
import { PracticeApp } from "../src/practice/PracticeApp";

afterEach(cleanup);
beforeEach(() => {
  window.scrollTo = () => undefined;
});

const BASE = "https://otc.example";
const DRAFT = `practice-${"ab12".repeat(8)}`;
const PLAYERS = [
  { playerId: "9509", name: "Ja'Marr Chase", position: "WR", nflTeam: "CIN", adp: 2.1 },
];

function memory(): TextStore {
  const data: Record<string, string> = { "ontheclock.practice.v1": DRAFT };
  return { getItem: (k) => data[k] ?? null, setItem: (k, v) => void (data[k] = v) };
}

function auction(extra: Partial<PracticeState> = {}): PracticeState {
  return {
    draftId: DRAFT,
    slot: 3,
    managerId: "m3",
    teams: 8,
    rounds: 15,
    picksMade: 2,
    totalPicks: 120,
    complete: false,
    yourTurn: false,
    clock: null,
    clockTeam: null,
    recent: [],
    mine: [
      {
        pickNo: 1,
        round: 1,
        team: "You",
        isYou: true,
        kept: false,
        name: "Bijan Robinson",
        position: "RB",
        price: 40,
        playerId: null,
        nflTeam: null,
      },
    ],
    leaguemates: [],
    notes: [],
    auction: {
      budget: 200,
      budgetLeft: 160,
      maxBid: 146,
      spotsLeft: 15,
      phase: "bid",
      block: {
        playerId: "4866",
        name: "Saquon Barkley",
        position: "RB",
        nflTeam: "PHI",
        nominator: "Team 4",
      },
      lastSale: null,
    },
    byHand: false,
    entered: [],
    canUndo: false,
    ...extra,
  };
}

type Seen = { url: string; method: string };

function page(answer: (seen: Seen) => { status: number; body?: unknown }): {
  seen: Seen[];
  options: () => ChannelOptions | null;
} {
  const seen: Seen[] = [];
  let latest: ChannelOptions | null = null;
  const fetch: PracticeFetch = (url, init) => {
    const one = { url, method: init.method ?? "GET" };
    seen.push(one);
    const a = answer(one);
    return Promise.resolve({ status: a.status, json: () => Promise.resolve(a.body) });
  };
  render(
    <PracticeApp
      serverUrl={BASE}
      storage={memory()}
      fetch={fetch}
      createClient={(options) => {
        latest = options;
        return { start: () => undefined, stop: () => undefined, retry: () => undefined };
      }}
    />,
  );
  return { seen, options: () => latest };
}

const normal = (state: PracticeState) => (one: Seen) =>
  one.url.includes("/players")
    ? { status: 200, body: { players: PLAYERS } }
    : { status: 200, body: state };

describe("a practice auction the server has lost", () => {
  it("shows the ended card, not the bid form, when a bid finds no draft", async () => {
    page((one) =>
      one.url.endsWith("/bid") ? { status: 404, body: { detail: "gone" } } : normal(auction())(one),
    );
    fireEvent.input(await screen.findByLabelText("The most you'll pay"), {
      target: { value: "30" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Bid/ }));
    await screen.findByText("This practice draft has ended");
    expect(screen.queryByRole("form", { name: "Up for bids" })).toBeNull();
    expect(screen.queryByText(/Sleeper: check/)).toBeNull();
    expect(screen.getAllByRole("button", { name: "Start a new one" })).toHaveLength(1);
  });

  it("shows the same card when the live channel says the draft is not found", async () => {
    const { options } = page(normal(auction()));
    await screen.findByText(/Up for bids:/);
    await waitFor(() => expect(options()).not.toBeNull());
    options()?.onStatus({ phase: "stopped", reason: "notFound", detail: "no such draft" });
    await screen.findByText("This practice draft has ended");
    expect(screen.queryByText(/Sleeper: check/)).toBeNull();
    expect(screen.queryByText("Not found")).toBeNull();
  });

  it("does not take other stops of the channel for a lost draft", async () => {
    const { options } = page(normal(auction()));
    await screen.findByText(/Up for bids:/);
    await waitFor(() => expect(options()).not.toBeNull());
    options()?.onStatus({ phase: "stopped", reason: "gaveUp", detail: "" });
    await screen.findByText(/Up for bids:/);
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
  });

  it("keeps the bid form and says why for any other refusal", async () => {
    page((one) =>
      one.url.endsWith("/bid")
        ? { status: 409, body: { detail: "not up for bids" } }
        : normal(auction())(one),
    );
    fireEvent.input(await screen.findByLabelText("The most you'll pay"), {
      target: { value: "30" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Bid/ }));
    await screen.findByText("not up for bids");
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
  });
});

describe("New draft in the middle of an auction", () => {
  it("asks first, and Stay keeps the auction", async () => {
    const { seen } = page(normal(auction()));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    const ask = await screen.findByRole("group", { name: /^Leave this auction\?/ });
    expect(ask.textContent).toMatch(/Your 1 player and \$160 left are lost/);
    fireEvent.click(screen.getByRole("button", { name: "Stay" }));
    expect(screen.queryByRole("group", { name: /^Leave this auction\?/ })).toBeNull();
    screen.getByText(/Up for bids:/);
    expect(seen.some((s) => s.method === "DELETE")).toBe(false);
  });

  it("leaves for the setup form once confirmed", async () => {
    page(normal(auction()));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    fireEvent.click(await screen.findByRole("button", { name: "Yes, leave" }));
    await screen.findByRole("button", { name: "Start the practice draft" });
  });

  it("counts players in the plural", async () => {
    const two = auction().mine[0]!;
    page(normal(auction({ mine: [two, { ...two, pickNo: 2, name: "Other Player" }] })));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    const ask = await screen.findByRole("group", { name: /^Leave this auction\?/ });
    expect(ask.textContent).toMatch(/Your 2 players and \$160 left are lost/);
  });

  it("shows no menu while the auction runs: a stray tap would leave it", async () => {
    page(normal(auction()));
    await screen.findByRole("button", { name: "New draft" });
    expect(screen.queryByRole("navigation", { name: "Handcuff pages" })).toBeNull();
  });

  it("gives way to the site's menu once the auction is complete", async () => {
    page(normal(auction({ complete: true })));
    fireEvent.click(await screen.findByRole("link", { name: "Practice" }));
    expect(screen.queryByRole("button", { name: "New draft" })).toBeNull();
    await screen.findByRole("button", { name: "Start the practice draft" });
  });

  it("asks in a snake draft half played too, and goes straight on with no player yet", async () => {
    const snake = auction({
      auction: null,
      clock: { pickNo: 3, round: 1, roundPick: 3, slot: 3, managerId: "m3" },
      yourTurn: true,
    });
    page(normal(snake));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    const ask = await screen.findByRole("group", { name: /^Leave this draft\?/ });
    expect(ask.textContent).toMatch(/Your 1 player is lost/);
    fireEvent.click(screen.getByRole("button", { name: "Stay" }));
    expect(screen.queryByRole("group", { name: /^Leave this draft\?/ })).toBeNull();
    cleanup();
    page(normal({ ...snake, mine: [] }));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    await screen.findByRole("button", { name: "Start the practice draft" });
  });

  it("goes straight away in an auction with no player bought yet", async () => {
    page(normal(auction({ mine: [] })));
    fireEvent.click(await screen.findByRole("button", { name: "New draft" }));
    await screen.findByRole("button", { name: "Start the practice draft" });
  });
});

describe("a finished draft the server has let go", () => {
  async function stillShown(state: PracticeState): Promise<void> {
    const { options } = page(normal(state));
    // The team on the board, not the same names under "Try it differently".
    const onBoard = { ignore: ".otp-differently *, script, style" };
    await screen.findByText("Bijan Robinson", onBoard);
    await waitFor(() => expect(options()).not.toBeNull());
    options()?.onStatus({
      phase: "waiting",
      attempt: 1,
      retryInMs: 1000,
      why: "closed",
      code: 1006,
    });
    options()?.onStatus({ phase: "connecting", attempt: 2 });
    options()?.onStatus({ phase: "stopped", reason: "notFound", detail: "no such draft" });
    await screen.findAllByText("Draft over");
    expect(screen.queryByText(/Reconnecting/)).toBeNull();
    expect(screen.queryByText("This practice draft has ended")).toBeNull();
    expect(screen.queryByText(/Sleeper: check/)).toBeNull();
    expect(screen.queryByText("Not found")).toBeNull();
    screen.getByText("Bijan Robinson", onBoard);
  }

  it("keeps a finished auction's team", async () => {
    await stillShown(auction({ complete: true }));
  });

  it("keeps a finished snake draft's team", async () => {
    await stillShown(auction({ complete: true, auction: null }));
  });

  it("keeps a finished by-hand draft's team", async () => {
    await stillShown(auction({ complete: true, auction: null, byHand: true }));
  });
});

describe("a bid typed as 0", () => {
  it("is told like any other number that can't be a bid, and sends nothing", async () => {
    const { seen } = page(normal(auction()));
    fireEvent.input(await screen.findByLabelText("The most you'll pay"), {
      target: { value: "0" },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Bid/ }));
    await screen.findByText(/at most \$146, or pass/);
    expect(seen.some((s) => s.url.endsWith("/bid"))).toBe(false);
  });

  it("is still a pass from the Pass button", async () => {
    const { seen } = page(normal(auction()));
    fireEvent.click(await screen.findByRole("button", { name: "Pass" }));
    await waitFor(() => expect(seen.some((s) => s.url.endsWith("/bid"))).toBe(true));
  });
});
