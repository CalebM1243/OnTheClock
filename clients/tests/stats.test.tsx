import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Scoreboard } from "../src/core/api.gen";
import { geometry, niceRange, scaleX, STACK_BELOW, ticks } from "../src/stats/charts";
import {
  loadStats,
  looksLikeScoreboard,
  NEEDS_HTTPS,
  STATS_PATH,
  type StatsFetch,
} from "../src/stats/load";
import { StatsApp } from "../src/stats/StatsApp";
import { headToHead, pooledEdge } from "../src/stats/pooled";
import { rival } from "../src/stats/StatsPage";
import { count, longDate, pct, points, seconds, signed } from "../src/stats/words";
import type { TextStore } from "../src/dashboard/remembered";

afterEach(cleanup);

/** The real data the server serves, so the page is tested on what it will show. */
const BOARD = JSON.parse(
  readFileSync(
    join(import.meta.dirname, "../../backend/src/ontheclock/showcase/scoreboard.json"),
    "utf-8",
  ),
) as Scoreboard;

const KEY = "ontheclock.dashboard.v1";
const TOKEN = "stats-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function answer(status: number, body: unknown = {}) {
  return { status, json: () => Promise.resolve(body) };
}

/** A server that wants `TOKEN`, or no key at all when `open`. */
function server(open = false) {
  const calls: { url: string; auth: string | undefined }[] = [];
  const fetch: StatsFetch = (url, init) => {
    const auth = init.headers.Authorization;
    calls.push({ url, auth });
    return Promise.resolve(
      open || auth === `Bearer ${TOKEN}` ? answer(200, BOARD) : answer(401, { detail: "no" }),
    );
  };
  return { calls, fetch };
}

describe("loadStats", () => {
  it("sends the key and reads the board", async () => {
    const { calls, fetch } = server();
    const loaded = await loadStats(fetch, "https://x.test", TOKEN);
    expect(loaded.kind).toBe("ok");
    expect(calls).toEqual([{ url: `https://x.test${STATS_PATH}`, auth: `Bearer ${TOKEN}` }]);
  });

  it("sends no header without a key", async () => {
    const { calls, fetch } = server(true);
    await loadStats(fetch, "https://x.test", "");
    expect(calls[0]?.auth).toBeUndefined();
  });

  it("never sends the key over plain http to another computer", async () => {
    const { calls, fetch } = server();
    const loaded = await loadStats(fetch, "http://ontheclock.example", TOKEN);
    expect(calls).toEqual([{ url: `http://ontheclock.example${STATS_PATH}`, auth: undefined }]);
    expect(loaded).toEqual({ kind: "problem", message: NEEDS_HTTPS });
  });

  it("still loads public stats over plain http, without the key", async () => {
    const { calls, fetch } = server(true);
    const loaded = await loadStats(fetch, "http://ontheclock.example", TOKEN);
    expect(loaded.kind).toBe("ok");
    expect(calls[0]?.auth).toBeUndefined();
  });

  it("sends the key over http to this computer", async () => {
    const { calls, fetch } = server();
    expect((await loadStats(fetch, "http://localhost:8000", TOKEN)).kind).toBe("ok");
    expect(calls[0]?.auth).toBe(`Bearer ${TOKEN}`);
  });

  it.each([
    [401, "", { kind: "needs-key", wrongKey: false }],
    [401, TOKEN, { kind: "needs-key", wrongKey: true }],
  ])("asks for a key on %i", async (status, token, expected) => {
    const loaded = await loadStats(() => Promise.resolve(answer(status)), "https://x.test", token);
    expect(loaded).toEqual(expected);
  });

  it.each([
    [429, "Wait a minute"],
    [503, "aren't open yet"],
    [500, "(500)"],
  ])("explains a %i", async (status, words) => {
    const loaded = await loadStats(
      () => Promise.resolve(answer(status, { detail: "x" })),
      "https://x.test",
      "",
    );
    expect(loaded.kind === "problem" && loaded.message).toContain(words);
  });

  it("refuses an answer that isn't the board", async () => {
    const loaded = await loadStats(
      () => Promise.resolve(answer(200, "<html>")),
      "https://x.test",
      "",
    );
    expect(loaded.kind).toBe("problem");
  });

  it("never throws when the network fails", async () => {
    const loaded = await loadStats(() => Promise.reject(new Error("down")), "https://x.test", "");
    expect(loaded.kind).toBe("problem");
  });

  it("gives up after its timeout", async () => {
    vi.useFakeTimers();
    try {
      const fetch: StatsFetch = (_url, init) =>
        new Promise((_resolve, reject) => {
          init.signal?.addEventListener("abort", () => reject(new Error("aborted")));
        });
      const pending = loadStats(fetch, "https://x.test", "", 50);
      await vi.advanceTimersByTimeAsync(60);
      expect((await pending).kind).toBe("problem");
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("looksLikeScoreboard", () => {
  it("accepts the real data and refuses others", () => {
    expect(looksLikeScoreboard(BOARD)).toBe(true);
    expect(looksLikeScoreboard(null)).toBe(false);
    expect(looksLikeScoreboard({ ...BOARD, speed: { rows: [] } })).toBe(false);
    expect(looksLikeScoreboard({ ...BOARD, edge: null })).toBe(false);
  });
});

describe("chart geometry", () => {
  it("puts labels beside the marks when wide and above them when narrow", () => {
    expect(geometry(900).stacked).toBe(false);
    expect(geometry(STACK_BELOW - 1).stacked).toBe(true);
    expect(geometry(10).width).toBe(240);
  });

  it("scales and clamps values into the plot", () => {
    const g = geometry(640);
    expect(scaleX(g, 0, 0, 100)).toBe(g.plotLeft);
    expect(scaleX(g, 100, 0, 100)).toBe(g.plotLeft + g.plotWidth);
    expect(scaleX(g, 500, 0, 100)).toBe(g.plotLeft + g.plotWidth);
    expect(scaleX(g, 5, 3, 3)).toBe(g.plotLeft);
  });

  it("rounds ranges to the step and always includes zero", () => {
    expect(niceRange([56, 84], 20)).toEqual([0, 100]);
    expect(niceRange([-13, 5], 10)).toEqual([-20, 10]);
  });

  it("thins ticks on a narrow chart", () => {
    expect(ticks(geometry(900), 0, 100, 20)).toEqual([0, 20, 40, 60, 80, 100]);
    expect(ticks(geometry(240), 0, 100, 10)).toEqual([0, 20, 40, 60, 80, 100]);
  });
});

describe("formats", () => {
  it("signs, percents and seconds", () => {
    expect([signed(70), signed(-3), signed(0)]).toEqual(["+70", "−3", "0"]);
    expect([pct(0.64), pct(0.147, 1)]).toEqual(["64%", "14.7%"]);
    expect([seconds(1.12), seconds(12)]).toEqual(["1.1 s", "12 s"]);
    expect([points(0.115), points(-0.02), points(0)]).toEqual(["+11.5 pts", "−2.0 pts", "0.0 pts"]);
  });
});

describe("StatsApp", () => {
  it("shows every headline number with its source when the key is remembered", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    render(<StatsApp serverUrl="https://x.test" storage={store} fetch={server().fetch} />);
    const pooled = pooledEdge(BOARD.edge)!;
    expect((await screen.findAllByText(signed(pooled.value))).length).toBeGreaterThan(0);
    expect(document.body.textContent).toContain(`${signed(pooled.low)} to ${signed(pooled.high)}`);
    for (const item of BOARD.highlights) expect(screen.getByText(item.title)).toBeTruthy();
    expect(screen.getAllByText("The test behind these numbers").length).toBeGreaterThanOrEqual(3);
    expect(document.querySelectorAll("svg.ots-chart").length).toBe(5 + 2 + 1);
    expect(document.querySelectorAll("svg title").length).toBeGreaterThan(10);
    const seasons = BOARD.seasons!.rows[0]!;
    expect(screen.getByRole("heading", { name: /^Advice made the playoffs in/ })).toBeTruthy();
    expect(document.body.textContent).toContain(
      `${pct(seasons.title.advice, 1)} vs ${pct(seasons.title.manager, 1)}`,
    );
    const auction = BOARD.auction!.rows[0]!;
    expect(screen.getByRole("heading", { name: /^Auction advice finished/ })).toBeTruthy();
    expect(document.body.textContent).toContain(
      `${signed(auction.points.value)} [${signed(auction.points.low)}, ${signed(auction.points.high)}]`,
    );
    expect(document.body.textContent).toContain(rival(auction.headroom));
    expect(document.body.textContent).toContain("Rival limit measured per price band");
  });

  it("leaves the auction section out when the server has none", async () => {
    const fetch: StatsFetch = () => Promise.resolve(answer(200, { ...BOARD, auction: null }));
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    await screen.findByText("How fast the advice arrives");
    expect(screen.queryByText(/^Auction advice finished/)).toBeNull();
    expect(document.querySelectorAll("svg.ots-chart").length).toBe(5 + 2);
  });

  it("leaves the head-to-head section out when the server has none", async () => {
    const fetch: StatsFetch = () => Promise.resolve(answer(200, { ...BOARD, seasons: null }));
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    await screen.findByText("How fast the advice arrives");
    expect(screen.queryByText(/^Advice made the playoffs in/)).toBeNull();
    expect(screen.queryByText(/won the league title/)).toBeNull();
    expect(document.querySelectorAll("svg.ots-chart").length).toBe(5 + 1);
  });

  it("asks for a key, keeps the dashboard's other settings, then shows the numbers", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: "", draftId: "123456", slots: { "123456": 3 } }));
    render(<StatsApp serverUrl="https://x.test" storage={store} fetch={server().fetch} />);
    const input = await screen.findByLabelText("Access key");
    fireEvent.input(input, { target: { value: ` ${TOKEN} ` } });
    fireEvent.submit(input.closest("form")!);
    await screen.findByText("By season, with and without pick odds");
    expect(JSON.parse(store.getItem(KEY)!)).toEqual({
      token: TOKEN,
      draftId: "123456",
      slots: { "123456": 3 },
    });
  });

  it("says when a key was wrong and ignores an empty one", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: "wrong", draftId: null, slots: {} }));
    const { calls, fetch } = server();
    render(<StatsApp serverUrl="https://x.test" storage={store} fetch={fetch} />);
    expect(await screen.findByText(/That key didn't work/)).toBeTruthy();
    fireEvent.submit(screen.getByLabelText("Access key").closest("form")!);
    expect(calls.filter((c) => c.url.endsWith(STATS_PATH)).length).toBe(1);
  });

  it("needs no key when the server's stats are public", async () => {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    expect(await screen.findByText(/^The model's first five guesses/)).toBeTruthy();
  });

  it("over plain http shows no key form and keeps the key unsent", async () => {
    const store = new Store();
    store.setItem(KEY, JSON.stringify({ token: TOKEN, draftId: null, slots: {} }));
    const { calls, fetch } = server();
    render(<StatsApp serverUrl="http://ontheclock.example" storage={store} fetch={fetch} />);
    expect(await screen.findByText(NEEDS_HTTPS)).toBeTruthy();
    expect(screen.queryByLabelText("Access key")).toBeNull();
    expect(calls.every((call) => call.auth === undefined)).toBe(true);
  });

  it("offers to try again after a problem", async () => {
    let calls = 0;
    const fetch: StatsFetch = (url) => {
      if (!url.endsWith(STATS_PATH)) return Promise.resolve(answer(404));
      calls += 1;
      return Promise.resolve(calls === 1 ? answer(500) : answer(200, BOARD));
    };
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    fireEvent.click(await screen.findByText("Try again"));
    await waitFor(() => expect(screen.getByText("How fast the advice arrives")).toBeTruthy());
  });
});

describe("answers first, in plain words", () => {
  async function shownBoard(): Promise<void> {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    await screen.findByText(/^The model's first five guesses/);
  }

  it("says who the real manager is under the main number", async () => {
    await shownBoard();
    expect(
      screen
        .getByText(
          /The real manager is whoever drafted that team, of any skill\. We have not shown that the draft advice beats the most active managers\.$/,
        )
        .closest("details"),
    ).toBeNull();
    // How far another season could fall is in the first chart's fold.
    const range = BOARD.edge.rows[0]!.withOddsAnySeason;
    const words = screen.getByText(new RegExp("In any season, with its own breakouts"));
    expect(words.textContent).toContain(`${signed(range.low)} to ${signed(range.high)}`);
    expect(words.closest("details")).not.toBeNull();
  });

  it("uses plain words, not log-loss or the model's file name", async () => {
    await shownBoard();
    const said = screen
      .queryAllByText(/log-loss/i)
      .filter((e) => e.closest(".ots-meaning") === null);
    expect(said).toEqual([]);
    expect(document.body.textContent).not.toContain("Archetypes");
    expect(
      screen.getAllByText("How surprised the model was by the real pick (lower is better)").length,
    ).toBeGreaterThan(0);
    expect(screen.getAllByText("Our model").length).toBeGreaterThan(0);
  });

  it("shows no file names, commit ids or typed arrows, and says when it was updated", async () => {
    await shownBoard();
    expect(document.body.textContent).not.toMatch(/docs\/|backend\/|\.md|\.py|\bcommit\b|→/);
    expect(screen.getByText(/^Updated 14 December 2026\. Every number measures/)).toBeTruthy();
    expect(document.querySelector("[data-commit]")?.getAttribute("data-commit")).toBe(BOARD.commit);
    expect(longDate("soon")).toBe("soon");
    // Speed and caching are together, closed, at the end.
    const speed = screen.getByText("Sleeper picks show up at once").closest("details");
    expect(speed?.open).toBe(false);
    expect(speed?.textContent).toContain("12 s to 0");
  });

  it("writes counts with thousands separators", async () => {
    await shownBoard();
    const drafts = BOARD.edge.rows.reduce((sum, row) => sum + row.drafts, 0);
    const seats = BOARD.edge.rows.reduce((sum, row) => sum + row.seats, 0);
    const sub = document.querySelector(".ots-hero")?.textContent ?? "";
    expect(sub).toContain(`${drafts.toLocaleString("en-US")} real Sleeper drafts`);
    expect(sub).toContain(`${seats.toLocaleString("en-US")} teams`);
    expect(count(1500)).toBe("1,500");
    expect(count(12)).toBe("12");
  });

  it("leaves 'Your past draft' out of the How it did links when no season is ready", async () => {
    const fetch: StatsFetch = (url) =>
      Promise.resolve(url.endsWith("/api/v1/rewind") ? answer(200, []) : answer(200, BOARD));
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    await screen.findByText(/^The model's first five guesses/);
    await waitFor(() => expect(screen.queryByText("Your past draft")).toBeNull());
    expect(screen.getAllByText("Strategies").length).toBeGreaterThan(0);
  });

  it("keeps the link when a season is ready, or when the server can't say", async () => {
    for (const rewind of [answer(200, ["2025"]), answer(500)]) {
      const fetch: StatsFetch = (url) =>
        Promise.resolve(url.endsWith("/api/v1/rewind") ? rewind : answer(200, BOARD));
      const { unmount } = render(
        <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />,
      );
      await screen.findByText(/^The model's first five guesses/);
      await new Promise((resolve) => setTimeout(resolve, 20));
      expect(screen.getAllByText("Your past draft").length).toBeGreaterThan(0);
      unmount();
    }
  });
});

describe("the headline is every season together", () => {
  const row = (season: string, value: number, low: number, high: number) => ({
    ...BOARD.edge.rows[0]!,
    season,
    withOdds: { value, low: value - 10, high: value + 10 },
    withOddsAnySeason: { value, low, high },
  });

  it("with one good and one bad season shows the joint result and range, not the good one", async () => {
    const edge = { ...BOARD.edge, rows: [row("2025", 100, 0, 200), row("2026", -20, -120, 80)] };
    const pooled = pooledEdge(edge)!;
    expect(pooled.value).toBe(40);
    expect(pooled.low).toBeLessThan(0);
    expect(pooled.high).toBeGreaterThan(40);
    expect(pooled.seasons).toEqual(["2025", "2026"]);
    const fetch: StatsFetch = () => Promise.resolve(answer(200, { ...BOARD, edge }));
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    await screen.findByText("How fast the advice arrives");
    const hero = document.querySelector(".ots-hero")!;
    expect(hero.querySelector("h2")?.textContent).toContain(`+40`);
    expect(hero.querySelector("h2")?.textContent).not.toContain("+100");
    expect(hero.querySelector("h2")?.textContent).toContain(
      `${signed(pooled.low)} to ${signed(pooled.high)}`,
    );
    expect(hero.querySelector(".ots-sub")?.textContent).toContain("2025 and 2026 together");
  });

  it("with one season uses that season's own range, and with none shows nothing", () => {
    const one = pooledEdge({ ...BOARD.edge, rows: [row("2025", 89, -12, 190)] })!;
    expect([one.value, one.low, one.high]).toEqual([89, -12, 190]);
    expect(pooledEdge({ ...BOARD.edge, rows: [] })).toBeNull();
  });

  it("prints the range as large as the number, with the bar under both", async () => {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    await screen.findByText("How fast the advice arrives");
    const big = [...document.querySelectorAll(".ots-hero h2 .ots-big")].map((e) => e.textContent);
    expect(big).toEqual(["+79", "+11 to +147"]);
    expect(document.querySelector(".ots-hero h2")?.lastElementChild?.className).toBe("ots-range");
  });
});

describe("How we tested", () => {
  it("holds the complete small print and both seasons' title numbers", async () => {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    await screen.findByText("How fast the advice arrives");
    const section = document.getElementById("how-we-tested")!;
    const text = section.textContent ?? "";
    expect(text).toContain("of any skill");
    expect(text).toContain("most active managers");
    expect(text).toContain("0.7 points a week");
    const head = headToHead(BOARD.seasons)!;
    expect(Math.round(head.titleLift * 100)).toBe(69);
    expect(text).toContain("69% more than the real managers");
    expect(text).toContain("weeks 11 to 13 as the playoffs");
    expect(text).toContain("2025 did most of it");
    expect(document.querySelector(".ots-hero")?.textContent).toContain("69% more");
    for (const row of BOARD.seasons!.rows.filter((r) => r.scope.startsWith("test part"))) {
      expect(text).toContain(`${row.season}:`);
      expect(text).toContain(`won the title ${pct(row.title.advice, 1)} vs`);
    }
  });
});

describe("the tables, for a keyboard and a screen reader (#1207)", () => {
  it("gives every table a name and a box that takes the keyboard to scroll it", async () => {
    const { fetch } = server(true);
    render(<StatsApp serverUrl="https://x.test" storage={new Store()} fetch={fetch} />);
    await waitFor(() => expect(document.querySelectorAll("table").length).toBeGreaterThan(2));
    const names = [...document.querySelectorAll("table")].map((table) => {
      const box = table.parentElement;
      expect(box?.getAttribute("role")).toBe("region");
      expect(box?.getAttribute("tabindex")).toBe("0");
      expect(box?.getAttribute("aria-label")).toBe(table.caption?.textContent);
      return table.caption?.textContent;
    });
    expect(new Set(names).size).toBe(names.length);
  });
});

describe("seasons of different lengths and sizes", () => {
  const row = (
    season: string,
    weeks: number,
    seats: number,
    value: number,
    low: number,
    high: number,
  ) => ({
    ...BOARD.edge.rows[0]!,
    season,
    weeks,
    seats,
    drafts: seats,
    withOdds: { value, low: value - 5, high: value + 5 },
    withOddsAnySeason: { value, low, high },
  });

  it("scales a 13-week season to 17 weeks before pooling, value and range", () => {
    const edge = {
      ...BOARD.edge,
      rows: [row("2025", 17, 1000, 100, 0, 200), row("2026", 13, 1000, 52, -13, 117)],
    };
    const pooled = pooledEdge(edge)!;
    expect(pooled.value).toBeCloseTo((100 + (52 * 17) / 13) / 2, 6);
    // each half-range scaled: 100 and 65 * 17/13, halved, added in quadrature
    const expected = Math.sqrt(50 ** 2 + ((65 * 17) / 13 / 2) ** 2);
    expect(pooled.high - pooled.value).toBeCloseTo(expected, 6);
    expect(pooled.value - pooled.low).toBeCloseTo(expected, 6);
  });

  it("matches the published figure on the real scoreboard (+79 [+11, +147] per 17 weeks)", () => {
    const pooled = pooledEdge(BOARD.edge)!;
    expect([pooled.value, pooled.low, pooled.high].map(Math.round)).toEqual([79, 11, 147]);
  });

  it("weights seasons by their seats", () => {
    const edge = {
      ...BOARD.edge,
      rows: [row("2025", 17, 3000, 100, 0, 200), row("2026", 17, 1000, 20, -80, 120)],
    };
    expect(pooledEdge(edge)!.value).toBe(80);
  });

  it("says per 17 weeks and that one season could end below zero", async () => {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    await screen.findByText("How fast the advice arrives");
    const hero = document.querySelector(".ots-hero")?.textContent ?? "";
    expect(hero).toContain("points per 17 weeks on average");
    expect(hero).toContain("one season alone could end below zero");
    expect(hero).not.toContain("in any season between");
  });
});

describe("the How we tested link", () => {
  it("is in the hero and the page scrolls to the section after it is drawn", async () => {
    const scroll = vi.fn();
    Element.prototype.scrollIntoView = scroll;
    history.replaceState(null, "", "/#how-we-tested");
    try {
      render(
        <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
      );
      await screen.findByText("How fast the advice arrives");
      await waitFor(() => expect(scroll).toHaveBeenCalled());
      expect(document.activeElement?.id).toBe("how-we-tested");
      const link = document.querySelector('.ots-hero a[href="#how-we-tested"]');
      expect(link?.textContent).toContain("How we tested");
    } finally {
      history.replaceState(null, "", "/");
    }
  });

  it("works its sentences out from the rows", async () => {
    render(
      <StatsApp serverUrl="https://x.test" storage={new Store()} fetch={server(true).fetch} />,
    );
    await screen.findByText("How fast the advice arrives");
    const text = document.getElementById("how-we-tested")?.textContent ?? "";
    expect(text).toContain("Scored on 13 weeks, with weeks 11 to 13 as the playoffs");
    expect(text).toContain("2025 did most of it");
    const seventeen = {
      ...BOARD,
      seasons: {
        ...BOARD.seasons!,
        rows: BOARD.seasons!.rows.map((r) =>
          r.season === "2026" ? { ...r, regularWeeks: 14, playoffWeeks: 3 } : r,
        ),
      },
    };
    cleanup();
    render(
      <StatsApp
        serverUrl="https://x.test"
        storage={new Store()}
        fetch={() => Promise.resolve(answer(200, seventeen))}
      />,
    );
    await screen.findByText("How fast the advice arrives");
    const later = document.getElementById("how-we-tested")?.textContent ?? "";
    expect(later).not.toContain("weeks 11 to 13");
    expect(later).toContain("weeks 15 to 17 as the playoffs");
  });
});
