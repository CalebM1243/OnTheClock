import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { DEFAULT_SETUP } from "../src/site/league-setup";
import { LeagueBar } from "../src/site/LeagueBar";

const store = { getItem: () => null, setItem: () => undefined, removeItem: () => undefined };

const bar = (
  <LeagueBar
    chip
    setup={DEFAULT_SETUP}
    onChange={() => undefined}
    storage={store}
    serverUrl="https://example.test"
    token="t"
    fetch={vi.fn(() => new Promise<never>(() => undefined))}
  />
);

afterEach(cleanup);

describe("the league as a chip", () => {
  it("is one button that says the settings and opens them", () => {
    render(bar);
    const chip = screen.getByRole("button", { name: /Settings.*Change/ });
    expect(chip.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(chip);
    expect(chip.getAttribute("aria-expanded")).toBe("true");
    expect(chip.textContent).toContain("Done");
  });
});
