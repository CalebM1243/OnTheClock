import { readFileSync } from "node:fs";
import { join } from "node:path";

import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { Strategies, Strategy } from "../src/core/api.gen";
import type { TextStore } from "../src/dashboard/remembered";
import type { StatsFetch } from "../src/stats/load";
import { loadStrategies, looksLikeStrategies, STRATEGIES_PATH } from "../src/strategies/load";
import { StrategiesApp } from "../src/strategies/StrategiesApp";
import {
  breakdown,
  chartRows,
  effects,
  partSeasons,
  plain,
  GROUPS,
  headline,
  reach,
  interval,
  shown,
  StrategiesPage,
  tenth,
  seen,
  SEEN_TEXT,
  VERDICT_TEXT,
} from "../src/strategies/StrategiesPage";

afterEach(cleanup);

/** The real data the server serves. */
const PAGE = JSON.parse(
  readFileSync(
    join(import.meta.dirname, "../../backend/src/ontheclock/showcase/strategies.json"),
    "utf-8",
  ),
) as Strategies;

const TOKEN = "strategies-token-0123456789";

class Store implements TextStore {
  readonly data = new Map<string, string>();
  getItem(key: string): string | null {
    return this.data.get(key) ?? null;
  }
  setItem(key: string, value: string): void {
    this.data.set(key, value);
  }
}

function server(open = false) {
  const calls: { url: string; auth: string | undefined }[] = [];
  const fetch: StatsFetch = (url, init) => {
    const auth = init.headers.Authorization;
    calls.push({ url, auth });
    const ok = open || auth === `Bearer ${TOKEN}`;
    return Promise.resolve({
      status: ok ? 200 : 401,
      json: () => Promise.resolve(ok ? PAGE : { detail: "no" }),
    });
  };
  return { calls, fetch };
}

describe("formatting", () => {
  it("signs every effect to one place", () => {
    expect(tenth(18.7)).toBe("+18.7");
    expect(tenth(-0.6)).toBe("-0.6");
    expect(tenth(0)).toBe("+0.0");
    expect(interval({ value: 1, low: -2, high: 3.25 })).toBe("+1.0 [-2.0, +3.3]");
  });

  it("has words for every verdict", () => {
    for (const s of PAGE.strategies) expect(VERDICT_TEXT[s.verdict]).toBeTruthy();
  });
});

describe("the data", () => {
  it("is what the page expects", () => {
    expect(looksLikeStrategies(PAGE)).toBe(true);
    expect(looksLikeStrategies({ strategies: [] })).toBe(false);
    expect(looksLikeStrategies({ strategies: [{ name: "x" }] })).toBe(false);
    expect(looksLikeStrategies("<html>")).toBe(false);
  });

  it("judges a strategy on its odds results where it has them", () => {
    const withOdds = PAGE.strategies.find((s) => s.withOdds.length > 0) as Strategy;
    expect(shown(withOdds)).toBe(withOdds.withOdds);
    const plain = PAGE.strategies.find((s) => s.withOdds.length === 0 && s.results.length > 0);
    expect(shown(plain as Strategy)).toBe((plain as Strategy).results);
  });

  it("charts every measured strategy's seasons and leaves pending ones out", () => {
    const rows = chartRows(PAGE.strategies);
    const measured = PAGE.strategies.filter((s) => s.results.length > 0);
    expect(rows).toHaveLength(measured.reduce((n, s) => n + shown(s).length, 0));
    expect(rows.every((r) => r.low <= r.value && r.value <= r.high)).toBe(true);
  });
});

describe("loadStrategies", () => {
  it("asks the strategies route with the key", async () => {
    const { calls, fetch } = server();
    const loaded = await loadStrategies(fetch, "https://otc.example", TOKEN);
    expect(loaded.kind).toBe("ok");
    expect(calls[0]).toEqual({
      url: "https://otc.example" + STRATEGIES_PATH,
      auth: `Bearer ${TOKEN}`,
    });
  });

  it("asks for a key when the server wants one", async () => {
    const { fetch } = server();
    expect(await loadStrategies(fetch, "https://otc.example", "")).toEqual({
      kind: "needs-key",
      wrongKey: false,
    });
  });

  it("refuses an answer of the wrong shape", async () => {
    const fetch: StatsFetch = () =>
      Promise.resolve({ status: 200, json: () => Promise.resolve({ edge: {} }) });
    const loaded = await loadStrategies(fetch, "https://otc.example", TOKEN);
    expect(loaded.kind).toBe("problem");
  });
});

function strategy(id: string, verdict: Strategy["verdict"], values: number[] = [5, 6]): Strategy {
  const result = (season: string, value: number) => ({
    season,
    seats: 600,
    weeks: 17,
    points: { value, low: value - 3, high: value + 3 },
    playoffs: { value: 1, low: -1, high: 3 },
  });
  return {
    id,
    name: `Strategy ${id}`,
    rule: `Rule ${id}`,
    finding: `Finding ${id}`,
    evidence: null,
    verdict,
    results: values.map((v, i) => result(String(2025 + i), v)),
    withOdds: [],
  };
}

function pageOf(...list: Strategy[]): Strategies {
  return { ...PAGE, strategies: list };
}

const BIG = [40, 30];

describe("the headline", () => {
  it("says it is two seasons and counts what clearly helped: none, one, several", () => {
    const none = [strategy("a", "hurts", BIG), strategy("b", "noise")];
    expect(headline(none)).toBe(
      "No strategy clearly beat the advice in the 2025 and 2026 seasons tested",
    );
    expect(headline([...none, strategy("c", "helps", BIG)])).toBe(
      "One strategy clearly beat the advice in the 2025 and 2026 seasons tested",
    );
    const three = ["c", "d", "e"].map((id) => strategy(id, "helps", BIG));
    expect(headline([...none, ...three])).toBe(
      "Three strategies clearly beat the advice in the 2025 and 2026 seasons tested",
    );
    const many = Array.from({ length: 12 }, (_, i) => strategy(`m${i}`, "helps", BIG));
    expect(headline(many)).toBe(
      "12 strategies clearly beat the advice in the 2025 and 2026 seasons tested",
    );
  });

  it("calls a small gap 'maybe', not 'clearly', however clean its interval", () => {
    const small = strategy("a", "helps", [19, 12]);
    expect(seen(small)).toBe("maybe-helps");
    expect(seen(strategy("b", "hurts", [-5, -1]))).toBe("maybe-hurts");
    expect(seen(strategy("c", "hurts", [-100, -26]))).toBe("hurts");
    expect(seen(strategy("g", "hurts", [-100, -25]))).toBe("maybe-hurts");
    expect(seen(strategy("d", "hurts", [-100, -24.9]))).toBe("maybe-hurts");
    expect(seen(strategy("e", "helps", [30, 26]))).toBe("helps");
    expect(seen(strategy("f", "noise", [90, 90]))).toBe("noise");
    expect(headline([small])).toBe(
      "No strategy clearly beat the advice in the 2025 and 2026 seasons tested; one maybe did",
    );
  });

  it("links how it was tested by name, not by a file's", () => {
    render(<StrategiesPage page={PAGE} />);
    expect(screen.getByRole("link", { name: "How we tested" })).toBeTruthy();
    expect(document.body.textContent).not.toMatch(/docs\/|backend\/|\.md|\.py|\bcommit\b|→/);
  });

  it("matches the real data: Robust RB is a maybe; Zero RB and early QB clearly hurt", () => {
    render(<StrategiesPage page={PAGE} />);
    expect(screen.getAllByRole("heading", { level: 2 })[0]?.textContent).toBe(
      headline(PAGE.strategies),
    );
    expect(headline(PAGE.strategies)).toContain("2025 and 2026");
    const verdictOf = (id: string): string =>
      seen(PAGE.strategies.find((s) => s.id === id) as Strategy);
    expect(verdictOf("robust-rb")).toBe("maybe-helps");
    expect(verdictOf("zero-rb")).toBe("hurts");
    expect(verdictOf("early-qb")).toBe("hurts");
    expect(verdictOf("bench-rb")).toBe("maybe-hurts");
    expect(verdictOf("handcuff")).toBe("maybe-hurts");
  });

  it("rounds a gap of nothing to a plain 0, with no sign", () => {
    expect(plain(0.1)).toBe("0");
    expect(plain(-0.4)).toBe("0");
    expect(plain(-0.6)).toBe("−1");
    expect(effects(strategy("z", "noise", [-0.4, 0.1]))).toBe("0 and 0 points a season");
    expect(effects(strategy("z", "noise", [-1.2, 0.2]))).toBe("−1 and 0 points a season");
  });

  it("says 2026 is not a whole season", () => {
    expect(partSeasons(PAGE.strategies)).toBe("2026 has 13 weeks so far");
    expect(breakdown(PAGE.strategies)).toContain("2026 has 13 weeks so far");
  });

  it("breaks down the rest and says why 'clearly' is a high bar", () => {
    const first = strategy("a", "helps", BIG);
    const list = [
      {
        ...first,
        results: first.results.map((r) => (r.season === "2026" ? { ...r, weeks: 13 } : r)),
      },
      strategy("b", "hurts", BIG),
      strategy("c", "noise"),
      strategy("d", "leans-hurts"),
      strategy("e", "pending", []),
      strategy("f", "helps"),
    ];
    expect(breakdown(list)).toBe(
      "Of 6 strategies tested: 1 clearly did worse; 1 showed no clear effect; 3 are maybe, mixed or waiting on data. Clearly means more than 25 points in each season. We drew that line by hand: two seasons are too few to be sure of smaller gaps. Points are per season; 2026 has 13 weeks so far.",
    );
  });
});

describe("the page", () => {
  it("reaches every strategy and every number on the data file", () => {
    render(<StrategiesPage page={PAGE} />);
    for (const s of PAGE.strategies) {
      const row = document.getElementById(`otg-${s.id}`) as HTMLElement;
      expect(row, s.name).toBeTruthy();
      const text = row.textContent ?? "";
      expect(text).toContain(s.name);
      expect(text).toContain(s.rule);
      expect(text).toContain(s.finding);
      if (typeof s.evidence === "string") expect(text).toContain(s.evidence);
      expect(text).toContain(SEEN_TEXT[seen(s)]);
      for (const r of [...s.results, ...s.withOdds]) {
        expect(text).toContain(interval(r.points));
        expect(text).toContain(interval(r.playoffs));
      }
    }
    expect(document.body.textContent).toContain(PAGE.method);
    expect(document.querySelectorAll(".otg-row")).toHaveLength(PAGE.strategies.length);
  });

  it("groups strategies by verdict, each in one group only", () => {
    render(<StrategiesPage page={PAGE} />);
    const verdictsIn = new Map<string, string[]>();
    for (const group of document.querySelectorAll(".otg-group")) {
      const title = group.querySelector("h3")?.textContent ?? "";
      verdictsIn.set(
        title,
        [...group.querySelectorAll(".otg-row")].map((row) => row.id),
      );
    }
    const all = [...verdictsIn.values()].flat();
    expect(all.toSorted()).toEqual(PAGE.strategies.map((s) => `otg-${s.id}`).toSorted());
    const hurts = PAGE.strategies.filter((s) => seen(s) === "hurts").map((s) => `otg-${s.id}`);
    expect(verdictsIn.get(`Clearly hurts ${hurts.length}`)).toEqual(hurts);
    expect(hurts).toEqual(
      ["otg-early-qb", "otg-zero-rb"].sort((x, y) => hurts.indexOf(x) - hurts.indexOf(y)),
    );
  });

  it("shows the answer and each strategy's effect, with the details closed", () => {
    render(<StrategiesPage page={pageOf(strategy("a", "helps", [39.2, 32.4]))} />);
    expect(screen.getByText("+39 and +32 points a season")).toBeTruthy();
    for (const details of document.querySelectorAll("details")) {
      expect(details.open).toBe(false);
    }
  });

  it("draws one bar a season on one scale, left of the line for worse", () => {
    const page = pageOf(strategy("a", "helps", [30, 60]), strategy("b", "hurts", [-40, -20]));
    expect(reach(page.strategies)).toEqual({ down: 40, up: 60 });
    render(<StrategiesPage page={page} />);
    const bars = [...document.querySelectorAll<HTMLElement>(".otg-bars i")].map((bar) => [
      bar.className,
      bar.style.left,
      bar.style.width,
    ]);
    expect(bars).toEqual([
      ["otg-more", "40%", "30%"],
      ["otg-more", "40%", "60%"],
      ["otg-less", "0%", "40%"],
      ["otg-less", "20%", "20%"],
    ]);
    expect(document.querySelector(".otg-bars")?.getAttribute("aria-hidden")).toBe("true");
  });

  it("draws no bars for a strategy that wasn't measured", () => {
    render(<StrategiesPage page={pageOf(strategy("p", "pending", []))} />);
    expect(document.querySelector(".otg-bars")).toBeNull();
  });

  it("leaves out an empty group", () => {
    render(<StrategiesPage page={pageOf(strategy("a", "hurts", [-40, -30]))} />);
    expect(screen.getByRole("heading", { name: /^Clearly hurts/ })).toBeTruthy();
    expect(screen.queryByRole("heading", { name: /^Clearly helps/ })).toBeNull();
    expect(headline([strategy("a", "hurts", BIG)])).toMatch(/^No strategy clearly/);
  });

  it("shows the verdict word on a row in the mixed group", () => {
    render(<StrategiesPage page={pageOf(strategy("a", "leans-hurts"), strategy("b", "mixed"))} />);
    const rows = [...document.querySelectorAll(".otg-row > summary")].map((e) => e.textContent);
    expect(rows[0]).toContain("Leans hurts");
    expect(rows[1]).toContain("Mixed");
  });

  it("marks a strategy still waiting on data as pending, with no numbers", () => {
    render(<StrategiesPage page={pageOf(strategy("p", "pending", []))} />);
    expect(screen.getByText("Waiting on data", { selector: "h3" })).toBeTruthy();
    expect(effects(strategy("p", "pending", []))).toBe("Waiting on data");
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("describes a strategy measured elsewhere without a table", () => {
    const elsewhere: Strategy = {
      ...strategy("e", "too-small", []),
      evidence: "Measured in the auction test.",
    };
    render(<StrategiesPage page={pageOf(elsewhere)} />);
    expect(screen.getByText("Measured in the auction test.")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
    expect(effects(elsewhere)).toBe("Not measured here");
  });

  it("words one, two and three seasons of effects", () => {
    expect(effects(strategy("a", "helps", [3]))).toBe("+3 points a season");
    expect(effects(strategy("a", "helps", [3, -4]))).toBe("+3 and −4 points a season");
    expect(effects(strategy("a", "helps", [3, -4, 0]))).toBe("+3, −4 and 0 points a season");
  });

  it("groups cover every verdict exactly once", () => {
    const verdicts = GROUPS.flatMap((g) => g.verdicts);
    expect(new Set(verdicts).size).toBe(verdicts.length);
    expect(verdicts.toSorted()).toEqual(Object.keys(SEEN_TEXT).toSorted());
  });
});

describe("StrategiesApp", () => {
  it("asks for the key, keeps it, and shows the page", async () => {
    const { fetch } = server();
    const storage = new Store();
    render(<StrategiesApp serverUrl="https://otc.example" storage={storage} fetch={fetch} />);
    const input = await screen.findByLabelText("Access key");
    fireEvent.input(input, { target: { value: TOKEN } });
    fireEvent.submit(input.closest("form") as HTMLFormElement);
    await waitFor(() => expect(screen.getByText("Draft strategies")).toBeTruthy());
    expect([...storage.data.values()].join("")).toContain(TOKEN);
  });

  it("shows the page with no key when the server is open", async () => {
    const { fetch } = server(true);
    render(<StrategiesApp serverUrl="https://otc.example" storage={new Store()} fetch={fetch} />);
    await waitFor(() => expect(screen.getByText("Draft strategies")).toBeTruthy());
  });
});
