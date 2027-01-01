/** After a practice draft: the site's menu is back, and one row leads on. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { NextRow, nextStep, PastYearRow } from "../src/practice/next";
import { SETUP_KEY } from "../src/site/league-setup";
import { READY_KEY } from "../src/site/ready";

const NOW = Date.UTC(2027, 7, 15, 12);
const DAY = 86_400_000;

function store(values: Record<string, unknown>) {
  const data = new Map(Object.entries(values).map(([k, v]) => [k, JSON.stringify(v)]));
  return {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
  };
}

const league = (facts?: { dateMs: number | null; drafted: boolean }) =>
  store({
    [SETUP_KEY]: { source: { kind: "sleeper", id: "100000001", name: "Sunday Crew" } },
    ...(facts === undefined
      ? {}
      : { [READY_KEY]: { facts: { "sleeper:100000001": { ...facts, readAt: NOW } } } }),
  });

afterEach(cleanup);

describe("what comes after a practice draft", () => {
  it("goes back to a league that hasn't drafted, with the days left when known", () => {
    expect(nextStep(league({ dateMs: NOW + 13 * DAY, drafted: false }), NOW)).toEqual({
      title: "Back to Sunday Crew",
      line: "your draft is in 13 days",
    });
    expect(nextStep(league({ dateMs: NOW + DAY, drafted: false }), NOW).line).toBe(
      "your draft is in 1 day",
    );
    expect(nextStep(league({ dateMs: NOW - 3 * DAY, drafted: false }), NOW).line).toBeNull();
    expect(nextStep(league(), NOW)).toEqual({ title: "Back to Sunday Crew", line: null });
  });

  it("goes to the week once the league has drafted", () => {
    expect(nextStep(league({ dateMs: null, drafted: true }), NOW).title).toBe("See your week");
  });

  it("offers to connect a league when there is none", () => {
    render(<NextRow storage={store({})} />);
    const link = screen.getByRole("link", { name: "Connect your league" });
    expect(link.getAttribute("href")).toBe("../league/");
  });
});

describe("the way to a past year", () => {
  it("is one row that says which years there are", () => {
    render(<PastYearRow />);
    const link = screen.getByRole("link", { name: /^Draft a past year/ });
    expect(link.getAttribute("href")).toBe("../past-year/");
    expect(link.textContent).toContain("Any season from 2015 to 2025");
  });
});
