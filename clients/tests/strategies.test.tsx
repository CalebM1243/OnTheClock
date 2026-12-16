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
  chartRows,
  interval,
  shown,
  StrategiesPage,
  tenth,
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

describe("the page", () => {
  it("shows every strategy with its verdict, best first", () => {
    render(<StrategiesPage page={PAGE} />);
    const headings = screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent);
    expect(headings.slice(1)).toEqual(PAGE.strategies.map((s) => s.name));
    for (const s of PAGE.strategies) {
      expect(screen.getAllByText(VERDICT_TEXT[s.verdict]).length).toBeGreaterThan(0);
    }
  });

  it("shows each season's effect with its interval", () => {
    render(<StrategiesPage page={PAGE} />);
    const first = PAGE.strategies[0] as Strategy;
    for (const r of shown(first)) {
      expect(screen.getAllByText(interval(r.points)).length).toBeGreaterThan(0);
    }
  });

  it("marks a strategy still waiting on data as pending, with no numbers", () => {
    const pending = PAGE.strategies.find((s) => s.verdict === "pending");
    if (pending === undefined) return;
    render(<StrategiesPage page={{ ...PAGE, strategies: [pending] }} />);
    expect(screen.getByText("Pending data")).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
  });

  it("shows where a strategy measured another way got its numbers, with no table", () => {
    const elsewhere = PAGE.strategies.find((s) => s.evidence !== null && s.results.length === 0);
    if (elsewhere === undefined) return;
    render(<StrategiesPage page={{ ...PAGE, strategies: [elsewhere] }} />);
    expect(screen.getByText(elsewhere.evidence as string)).toBeTruthy();
    expect(screen.queryByRole("table")).toBeNull();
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
