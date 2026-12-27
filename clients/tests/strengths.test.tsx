// Strength by position under the power rankings (issue #1984).
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { PowerTeamOut, StrengthsOut, TeamStrengthOut } from "../src/core/api.gen";
import { barOf, StrengthsCard, summaryOf } from "../src/league/Strengths";
import { loadStrengths, looksLikeStrengths } from "../src/league/strengths-load";

afterEach(cleanup);

const team = (id: number, places: Record<string, number>): TeamStrengthOut => ({
  team: id,
  positions: Object.entries(places).map(([position, place]) => ({
    position,
    points: 30 - place,
    place,
  })),
});
const FOUND: StrengthsOut = {
  week: 9,
  weeks: 6,
  teams: [team(1, { QB: 2, RB: 1, TE: 3 }), team(2, { QB: 1, RB: 3, TE: 2 }), team(3, { QB: 3, RB: 2, TE: 1 })],
}; // prettier-ignore
const NAMES = [2, 1, 3].map((id) => ({ team: id, name: `Team ${id}` })) as PowerTeamOut[];
const words = (node: Element | null): string =>
  (node?.textContent ?? "").replace(/\s+/g, " ").trim();
const card = (loaded: Parameters<typeof StrengthsCard>[0]["loaded"], onAgain = vi.fn()) =>
  render(<StrengthsCard loaded={loaded} names={NAMES} mine={1} onAgain={onAgain} />)
    .container as HTMLElement;
const rows = (page: HTMLElement): string[] =>
  [...page.querySelectorAll(".otl-str-rows li")].map(words);

describe("strength by position", () => {
  it("opens on your team, a row a position, with a way to Trades", () => {
    const page = card({ kind: "ok", strengths: FOUND });
    const picker = screen.getByRole<HTMLSelectElement>("combobox");
    expect(picker.value).toBe("1");
    expect([...picker.options].map(words)).toEqual(["Team 2", "Team 1 (you)", "Team 3"]);
    expect(rows(page)).toEqual([
      "QB 28.0 pts 2nd of 3",
      "RB 29.0 pts 1st of 3",
      "TE 27.0 pts 3rd of 3",
    ]);
    expect(screen.getByRole("link", { name: /Find a trade/ }).getAttribute("href")).toBe("#trade");
  });

  it("shows the team picked", () => {
    const page = card({ kind: "ok", strengths: FOUND });
    fireEvent.change(screen.getByRole("combobox"), { target: { value: "2" } });
    expect(rows(page)[0]).toBe("QB 29.0 pts 1st of 3");
  });

  it("names the strongest and weakest only when three places apart", () => {
    expect(summaryOf(team(1, { QB: 5, WR: 2, TE: 11 }))).toBe(
      "Strongest at WR (2nd). Weakest at TE (11th).",
    );
    expect(summaryOf(team(1, { QB: 4, WR: 2, TE: 5 }))).toBe(
      "Strongest at WR (2nd). Weakest at TE (5th).",
    );
    expect(summaryOf(team(1, { QB: 4, WR: 2, TE: 3 }))).toBe("About even everywhere.");
    expect(summaryOf(team(1, {}))).toBe("About even everywhere.");
  });

  it("draws the bar from the lowest to the highest with the middle marked", () => {
    expect(barOf(FOUND.teams, "QB", 29)).toEqual({ fill: 1, middle: 0.5 });
    expect(barOf(FOUND.teams, "QB", 27)).toEqual({ fill: 0, middle: 0.5 });
    expect(barOf([team(1, { QB: 1 })], "QB", 29)).toEqual({ fill: 1, middle: 1 });
    const two = [team(1, { QB: 1 }), team(2, { QB: 3 })];
    expect(barOf(two, "QB", 28).middle).toBe(0.5);
  });

  it("waits, then says a lost read in one row that asks again", () => {
    expect(words(card(null))).toContain("Reading each team's strength…");
    cleanup();
    const again = vi.fn();
    card({ kind: "problem", message: "Too many tries." }, again);
    fireEvent.click(screen.getByRole("button", { name: /again/i }));
    expect(again).toHaveBeenCalled();
  });

  it("is not there with nothing to show", () => {
    expect(card({ kind: "none" }).childElementCount).toBe(0);
    cleanup();
    expect(card({ kind: "ok", strengths: { ...FOUND, teams: [] } }).childElementCount).toBe(0);
  });

  it("reads the answer, and takes a finished season as nothing to show", async () => {
    const answer = (status: number, body: unknown) =>
      vi.fn(() => Promise.resolve(new Response(JSON.stringify(body), { status })));
    const read = (status: number, body: unknown) =>
      loadStrengths(answer(status, body), "https://x.test", "k", "sleeper", "1");
    await waitFor(async () => expect((await read(200, FOUND)).kind).toBe("ok"));
    expect((await read(409, {})).kind).toBe("none");
    expect((await read(404, {})).kind).toBe("none");
    expect((await read(500, {})).kind).toBe("problem");
    expect((await read(200, { teams: 3 })).kind).toBe("problem");
    expect(looksLikeStrengths(null)).toBe(false);
  });
});
