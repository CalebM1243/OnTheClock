import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { App, type TextStore } from "../src/dashboard/app";

const store: TextStore = {
  getItem: () => null,
  setItem: () => undefined,
};

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

describe("the draft page's link to the League page (#1618)", () => {
  it.each([
    ["2026-07-01", "Your league"],
    ["2026-08-20", "Your league"],
    ["2026-10-20", "Your league this week"],
    ["2027-01-20", "Your league"],
  ])("on %s reads %s", (day, words) => {
    vi.useFakeTimers({ toFake: ["Date"] });
    vi.setSystemTime(new Date(`${day}T17:00:00Z`));
    render(<App serverUrl="https://x.test" storage={store} />);
    expect(screen.getByRole("link", { name: words }).getAttribute("href")).toBe("/app/league/");
  });
});
