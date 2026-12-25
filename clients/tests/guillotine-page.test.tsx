/** The guillotine calculator (#1379) as the build draws it, and as it answers typing. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { drawing, withDrawing } from "../scripts/drawn-page-plugin.mjs";
import { GuillotinePage, nearestCell } from "../src/guillotine/GuillotinePage";

afterEach(cleanup);

const SHELL =
  '<html lang="en"><head><title>x</title></head><body><main id="app"></main></body></html>';

const type = (label: string, value: string): void => {
  fireEvent.input(screen.getByLabelText(label), { target: { value } });
};

describe("the built page", () => {
  it("has the answer, the headings and both tables without any script", async () => {
    const html = withDrawing(SHELL, await drawing("/guillotine/index.html"));
    const page = new DOMParser().parseFromString(html, "text/html");
    expect(page.querySelector("h1")?.textContent).toBe("Guillotine survival calculator");
    expect(page.querySelector(".otgl-big")?.textContent).toBe("88% to survive");
    expect([...page.querySelectorAll("h2")].map((h) => h.textContent)).toEqual([
      "Chance of going out",
      "Were the chances right?",
      "How guillotine leagues work",
    ]);
    const [everyone, checked] = page.querySelectorAll(".otgl-table tbody");
    expect(everyone?.querySelectorAll("tr")).toHaveLength(5);
    expect(checked?.querySelectorAll("tr")).toHaveLength(5);
    expect(checked?.textContent).toContain("14.8%");
  });
});

describe("the calculator", () => {
  it("answers as the numbers change, and says why when they can't be", () => {
    render(<GuillotinePage />);
    expect(screen.getByText("88%")).toBeTruthy();
    expect(screen.getByText("An average team: 92%.")).toBeTruthy();
    type("Your projection", "80");
    expect(screen.getByText("52%")).toBeTruthy();
    type("Lowest other team", "120");
    expect(screen.getByText(/can't all be true/)).toBeTruthy();
    type("Lowest other team", "");
    expect(screen.getByText(/Fill in all three projections/)).toBeTruthy();
    type("Lowest other team", "98");
    type("Teams left", "2");
    expect(document.querySelector(".otgl-big")?.textContent).toMatch(/to win$/);
  });

  it("takes a comma as the decimal point, and sends nothing anywhere", () => {
    render(<GuillotinePage />);
    type("Your projection", "104,5");
    expect(screen.getByText("88%")).toBeTruthy();
    expect(document.querySelector("form")?.getAttribute("action")).toBeNull();
  });

  it("marks the row and column nearest to what was typed, in words too", () => {
    expect(nearestCell({ teams: 12, mine: 104.5, average: 110, lowest: 98 })).toEqual({
      row: 1,
      column: 1,
    });
    expect(nearestCell({ teams: 2, mine: 130, average: 0, lowest: 100 })).toEqual({
      row: 4,
      column: 4,
    });
    render(<GuillotinePage />);
    const marked = document.querySelector('td[data-near="true"]');
    expect(marked?.textContent).toBe("17%");
    expect(document.querySelectorAll('th[data-near="true"] .ot-sr:last-child')).toHaveLength(2);
  });
});

describe("the next step", () => {
  it("is a quiet link to the front page where nobody may sign up", () => {
    render(<GuillotinePage />);
    const link = screen.getByRole("link", { name: /How it works/ });
    expect(link.getAttribute("href")).toBe("../");
    expect(document.querySelector('[data-kind="primary"]')).toBeNull();
  });
});
