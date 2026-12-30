// @vitest-environment happy-dom
/** The trade chart and the trade check as one page (issue #3009). */
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { readFileSync } from "node:fs";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { TextStore } from "../src/dashboard/remembered";
import { tradeChartCard } from "../src/share/trade-chart-card";
import { DEFAULT_SETUP, SETUP_KEY } from "../src/site/league-setup";
import { onward } from "../src/site/opens";
import { leaveTrade } from "../src/tradecheck/carry";
import { missingWords, rulesWords, total } from "../src/tradechart/load";
import { whoIn, withList } from "../src/tradechart/trade";
import { TradeChartApp } from "../src/tradechart/TradeChartApp";

afterEach(() => {
  cleanup();
  history.replaceState(null, "", "/app/trade-chart/");
});

const found = (playerId: string, name: string, position = "RB") => ({
  playerId,
  name,
  position,
  team: "KC",
});
const BACK = found("1", "Top Back");
const NEXT = found("2", "Next Back");
const BOOT = found("9", "Long Boot", "K");

const charted = (p: typeof BACK, value: number) => ({
  ...p,
  injury: null,
  value,
  change: null,
  mine: false,
});
const chartOf = (week: number) => ({
  week,
  weeksCounted: 17 - week,
  late: week >= 12,
  projectionsAt: null,
  players: [charted(BACK, 64), charted(NEXT, 30), charted(found("3", "Third Back"), 20)],
});
const CHECK = {
  week: 9,
  weeksCounted: 6,
  change: 6.6,
  withTeam: false,
  give: [],
  get: [{ ...NEXT, injury: "Questionable", worth: 8.6 }],
  dropped: ["Bench Man"],
  projectionsAt: null,
  notes: ["A note of the server's."],
};

/** The server's own reasons (api/trade_chart.py, api/trade_check.py). */
const CHART_BEFORE = "The trade chart opens with week 1 of the season.";
const CHART_AFTER =
  "The trade chart has ended for this season. It opens again with week 1 of the next.";
const CHECK_AFTER =
  "The fantasy season is over. The trade check opens again with week 1 of the next.";

interface Said {
  readonly status: number;
  readonly body: unknown;
}
const ok = (body: unknown): Said => ({ status: 200, body });
const no = (detail: string): Said => ({ status: 409, body: { detail } });

const answerOf = ({ status, body }: Said) => ({ status, json: () => Promise.resolve(body) });

function server(chart: Said | "slow" = ok(chartOf(9)), check: Said = ok(CHECK)) {
  return vi.fn((url: string, _init: { body?: string }) => {
    if (url.includes("/trade-chart")) {
      return chart === "slow" ? new Promise<never>(() => {}) : Promise.resolve(answerOf(chart));
    }
    if (url.includes("/trade-check")) return Promise.resolve(answerOf(check));
    if (url.includes("/keepers/players")) {
      const all = [BACK, NEXT, BOOT];
      const typed = new URL(url, "https://h.test").searchParams;
      const words = [...typed.values()].join(" ").toLowerCase();
      return Promise.resolve(answerOf(ok(all.filter((p) => p.name.toLowerCase().includes(words)))));
    }
    return Promise.resolve(answerOf({ status: 404, body: {} }));
  });
}

function store(): TextStore {
  const kept = new Map<string, string>();
  return { getItem: (k) => kept.get(k) ?? null, setItem: (k, v) => void kept.set(k, v) };
}

function open(fetch = server(), storage = store()) {
  render(<TradeChartApp serverUrl="https://h.test" storage={storage} fetch={fetch} />);
  return fetch;
}

const tap = async (name: string): Promise<void> => {
  fireEvent.click(await screen.findByRole("button", { name }));
};
async function type(label: string, name: string): Promise<void> {
  const box = screen.getByLabelText(label);
  fireEvent.input(box, { target: { value: name } });
  const results = await waitFor(() => {
    const list = box.closest(".otk-search")?.querySelector<HTMLElement>(".otk-found");
    if (!list) throw new Error("no results yet");
    return list;
  });
  fireEvent.click(within(results).getByRole("button"));
}
const side = (title: string): HTMLElement =>
  screen.getAllByRole("heading", { name: title })[0]?.closest(".ottb-pick") as HTMLElement;
const check = (): HTMLElement => screen.getByRole("button", { name: "Check the trade" });
const asked = (fetch: ReturnType<typeof server>, part: string): string[] =>
  fetch.mock.calls.map((c) => c[0]).filter((url) => url.includes(part));

describe("sums and words", () => {
  it("never counts a player with no value as 0 without saying it", () => {
    expect(total([64, null])).toEqual({ sum: 64, missing: 1 });
    expect(missingWords(1)).toBe(", and 1 player not on the chart");
    expect(missingWords(2)).toBe(", and 2 players not on the chart");
    const card = tradeChartCard({
      give: [{ playerId: "9", name: "Long Boot", value: null }],
      get: [],
      players: [],
      weeks: "the 6 weeks left",
    });
    expect(card.alt).toContain("Give: Long Boot not on the chart, total 0, and 1 player not");
  });

  it("says when the league doesn't score as the chart does", () => {
    expect(rulesWords({ ...DEFAULT_SETUP, passTd: 4, tePremium: 0 })).toBeNull();
    expect(rulesWords({ ...DEFAULT_SETUP, passTd: 6, tePremium: 0 })).toBe(
      "The values count 4 points for a passing touchdown. The check uses your league's rules.",
    );
    expect(rulesWords({ ...DEFAULT_SETUP, passTd: 4, tePremium: 0.5 })).toContain(
      "no tight end bonus",
    );
  });

  it("keeps a player in one list only", () => {
    const lists = { give: [], get: [BACK], team: [NEXT] };
    expect(withList(lists, "give", [BACK, NEXT])).toEqual({
      give: [BACK, NEXT],
      get: [],
      team: [],
    });
  });
});

describe("the joined page", () => {
  it("finds anybody by name, beside the players tapped in the list", async () => {
    const fetch = open();
    await tap("Give Top Back");
    await type("Add a player you give", "Long Boot");
    expect(within(side("You give")).getByText("Not on the chart")).toBeTruthy();
    expect(side("You give").textContent).toContain("Total 64, and 1 player not on the chart");
    await type("Add a player you get", "Next Back");
    fireEvent.click(check());
    expect(await screen.findByText("You get more, by 1.1 points a week")).toBeTruthy();
    expect(screen.getByText("Questionable")).toBeTruthy();
    expect(screen.getByText("You would have to drop Bench Man.")).toBeTruthy();
    expect(screen.getByText("A note of the server's.")).toBeTruthy();
    expect(asked(fetch, "/trade-chart")).toHaveLength(1);
    // Any change to the question takes the answer away.
    await tap("Remove Long Boot");
    expect(screen.queryByText(/You get more/)).toBeNull();
    await tap("Clear");
    expect(side("You give").textContent).toContain("Nobody yet.");
  });

  it("moves a kept player to the side he is given on", async () => {
    const fetch = open();
    await screen.findByText("Top Back");
    await tap("Find a player by name");
    await type("Add a player you keep", "Top Back");
    await tap("Give Top Back");
    await tap("Get Next Back");
    fireEvent.click(check());
    await screen.findByText(/points a week/);
    const body = JSON.parse(
      fetch.mock.calls.find(([u]) => u.endsWith("/trade-check"))?.[1].body ?? "{}",
    );
    expect(body).toMatchObject({ give: ["1"], get: ["2"], team: [] });
  });

  it("shows one verdict at a time when the sides are uneven", async () => {
    open();
    await tap("Give Top Back");
    await tap("Get Next Back");
    await tap("Get Third Back");
    expect(await screen.findByText(/The check says/)).toBeTruthy();
    fireEvent.click(check());
    expect(await screen.findByText("You get more, by 1.1 points a week")).toBeTruthy();
    expect(screen.queryByText(/The check says/)).toBeNull();
    expect(screen.getByText(/Two times 30 isn't 60/)).toBeTruthy();
  });

  it("never shows a late answer to an older question", async () => {
    const waiting: ((change: number) => void)[] = [];
    const inner = server();
    const fetch = vi.fn((url: string, init: { body?: string }) =>
      url.endsWith("/trade-check")
        ? new Promise<ReturnType<typeof answerOf>>((done) => {
            waiting.push((change) => done(answerOf(ok({ ...CHECK, change }))));
          })
        : inner(url, init),
    );
    open(fetch);
    await tap("Give Top Back");
    await tap("Get Next Back");
    fireEvent.click(check());
    await tap("Get Next Back");
    await tap("Get Third Back");
    fireEvent.click(screen.getByRole("button", { name: "Check the trade" }));
    await waitFor(() => expect(waiting).toHaveLength(2));
    waiting[1]?.(-6);
    waiting[0]?.(60);
    expect(await screen.findByText("You give more, by 1.0 points a week")).toBeTruthy();
    expect(screen.queryByText(/You get more/)).toBeNull();
  });

  it("keeps the players through a chart that failed and was asked again", async () => {
    let tries = 0;
    const inner = server();
    const down = server({ status: 503, body: {} });
    const fetch = vi.fn((url: string, init: { body?: string }) =>
      url.includes("/trade-chart") && tries++ === 0 ? down(url, init) : inner(url, init),
    );
    open(fetch);
    await screen.findByRole("button", { name: "Try again" });
    await type("Add a player you give", "Top Back");
    await tap("Try again");
    expect(await screen.findByRole("button", { name: "Give Next Back" })).toBeTruthy();
    expect(side("You give").textContent).toContain("Total 64");
  });

  it("takes a trade carried over, and one named in the address", async () => {
    const storage = store();
    leaveTrade(storage, { give: [BACK], get: [] });
    history.replaceState(null, "", "/app/trade-chart/?get=2");
    open(server(), storage);
    await screen.findByRole("button", { name: "Remove Next Back" });
    expect(within(side("You give")).getByRole("button", { name: "Remove Top Back" })).toBeTruthy();
    await waitFor(() => expect(new URLSearchParams(location.search).get("give")).toBe("1"));
    expect(new URLSearchParams(location.search).get("get")).toBe("2");
  });

  it("keeps a player who isn't on the chart through a reload or a sent link", async () => {
    open();
    await screen.findByText("Top Back");
    await tap("Give Top Back");
    await type("Add a player you give", "Long Boot");
    await waitFor(() => expect(location.search).toContain("who="));
    const sent = location.search;
    cleanup();
    history.replaceState(null, "", `/app/trade-chart/${sent}`);
    open();
    await screen.findByRole("button", { name: "Remove Long Boot" });
    await screen.findByRole("button", { name: "Remove Top Back" });
    expect(side("You give").textContent).toContain("Total 64, and 1 player not on the chart");
    expect(location.search).toBe(sent);
  });

  it("reads no player out of a spoiled address", () => {
    expect(whoIn("?who=<b>~K~KC~x|9~K~KC~|8~nope~~Ann")).toEqual([
      { playerId: "8", name: "Ann", position: null, team: null },
    ]);
  });

  it.each([
    ["before week 1", no(CHART_BEFORE), no("The trade check opens with week 1 of the season.")],
    ["after the season", no(CHART_AFTER), no(CHECK_AFTER)],
    ["in week 17", no(CHART_AFTER), ok(CHECK)],
    ["while the chart is on its way", "slow" as const, ok(CHECK)],
    ["when the chart fails", { status: 500, body: {} }, ok(CHECK)],
  ])("can still name and check a trade %s", async (_when, chart, answer) => {
    open(server(chart, answer));
    await type("Add a player you give", "Top Back");
    await type("Add a player you get", "Next Back");
    expect(screen.queryByText("Total")).toBeNull();
    expect(screen.queryByText("Not on the chart")).toBeNull();
    fireEvent.click(check());
    const said =
      answer.status === 200 ? /You get more/ : (answer.body as { detail: string }).detail;
    expect(await screen.findByText(said)).toBeTruthy();
    if (chart !== "slow" && chart.status === 409) {
      expect(screen.getByText((chart.body as { detail: string }).detail)).toBeTruthy();
    }
  });

  it.each([1, 12, 16])("shows the values in week %i, and the late line when due", async (week) => {
    open(server(ok(chartOf(week))));
    await screen.findByRole("button", { name: "Give Top Back" });
    expect(screen.queryByText("Most leagues don't trade any more.") !== null).toBe(week >= 12);
  });

  it("says by the values when the league's rules differ", async () => {
    const storage = store();
    storage.setItem(SETUP_KEY, JSON.stringify({ ...DEFAULT_SETUP, passTd: 6 }));
    open(server(), storage);
    expect(await screen.findByText(/The check uses your league's rules/)).toBeTruthy();
  });
});

describe("the old address", () => {
  const page = (name: string): { opens?: string; search: { words: string } } =>
    JSON.parse(readFileSync(`src/dashboard/${name}/page.json`, "utf8"));

  it("sends the trade check on to the joined page", () => {
    expect(onward(page("trade-check").opens, "")).toBe("/app/trade-chart/");
  });

  it("is found by the words of both pages", () => {
    const words = page("trade-chart").search.words.split(" ");
    for (const word of page("trade-check").search.words.split(" ")) expect(words).toContain(word);
  });
});
