/** The guillotine calculator (#1379) as it answers typing; as built: drawn-pages.test.tsx. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import {
  GuillotinePage,
  nearestCell,
  TABLE_ABOVE,
  TABLE_TEAMS,
  tableRows,
} from "../src/guillotine/GuillotinePage";
import { percent, survival } from "../src/guillotine/survive";

afterEach(cleanup);

const type = (label: string, value: string): void => {
  fireEvent.input(screen.getByLabelText(label), { target: { value } });
};

const said = (): string | null | undefined => document.querySelector(".otgl-big")?.textContent;

describe("the calculator", () => {
  it("answers as the numbers change, and says why when they can't be", () => {
    render(<GuillotinePage />);
    expect(said()).toBe("88% to survive");
    expect(screen.getByText("An average team: 92%.")).toBeTruthy();
    type("Your projection", "80");
    expect(said()).toBe("52% to survive");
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
    expect(said()).toBe("88% to survive");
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
    // No one cell is boxed: its figure is for level rivals, not the typed week (#1457).
    expect(document.querySelector("td[data-near]")).toBeNull();
    expect(document.querySelectorAll('th[data-near="true"] .ot-sr:last-child')).toHaveLength(2);
  });
});

describe("the table", () => {
  it("shows the answer's own figure in all 25 cells when every rival is level", () => {
    const rows = tableRows();
    for (const [row, above] of TABLE_ABOVE.entries()) {
      for (const [column, teams] of TABLE_TEAMS.entries()) {
        const mine = 110 + above;
        // Level rivals: the lowest one is at the same 110 as the rest.
        const average = (mine + 110 * (teams - 1)) / teams;
        const answer = survival({ teams, mine, average, lowest: 110 });
        if (!answer.ok) throw new Error(answer.why);
        const said = percent(1 - answer.out)
          .replace("under ", "<")
          .replace("over ", ">");
        expect(rows[row]?.[column], `${above} above, ${teams} teams`).toBe(said);
      }
    }
  });
});

describe("the next step", () => {
  it("is a quiet link to the front page where nobody may sign up", () => {
    render(<GuillotinePage />);
    const link = screen.getByRole("link", { name: "See what Handcuff does" });
    expect(link.getAttribute("href")).toBe("../");
    expect(document.querySelector('[data-kind="primary"]')).toBeNull();
  });
});
