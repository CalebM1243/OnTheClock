/** A knocked-out guillotine team is told how it ended, on every page (#1463). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { Guillotine } from "../src/core/api.gen";
import { takeAskedWeek } from "../src/league/asked-week";
import { outOf, placeText } from "../src/league/guillotine-week";
import { KnockedOut } from "../src/league/KnockedOut";

const team = (teamId: number) => ({
  teamId,
  name: `Team ${teamId}`,
  mine: false,
  budgetLeft: null,
  waiverRank: null,
});
const gone = (teamId: number, week: number | null, mine = false) => ({
  teamId,
  name: `Team ${teamId}`,
  mine,
  week,
});

/** Seventeen teams: `in` still playing, the rest out. */
function league(out: Guillotine["out"], more: Partial<Guillotine> = {}): Guillotine {
  return {
    weeksLeft: 3,
    finalWeek: 17,
    teams: Array.from({ length: 17 - out.length }, (_, i) => team(i + 1)),
    teamsOut: out.length,
    out,
    youAreOut: true,
    outWeek: out.find((t) => t.mine)?.week ?? null,
    usesFaab: true,
    over: false,
    ...more,
  };
}
const earlier = (n: number, last: number) =>
  Array.from({ length: n }, (_, i) => gone(100 + i, last - i));

afterEach(cleanup);

describe("the place", () => {
  it("is the teams still in when you went out, last night or weeks ago", () => {
    const night = league([gone(17, 12, true), ...earlier(11, 11)]);
    expect(placeText(night)).toBe("6th of 17 teams");
    const ago = league([gone(20, 14), gone(21, 13), gone(17, 12, true), ...earlier(11, 11)]);
    expect(placeText(ago)).toBe("6th of 17 teams");
  });

  it("is last for the first team out", () => {
    expect(placeText(league([gone(17, 1, true)]))).toBe("17th of 17 teams");
  });

  it("is shared by two teams out in one week", () => {
    const both = league([gone(16, 12), gone(17, 12, true), ...earlier(10, 11)]);
    expect(placeText(both)).toBe("Tied for 6th of 17 teams");
  });

  it("is not said when another team's week is unknown: it could be above you", () => {
    expect(placeText(league([gone(17, 12, true), gone(16, null)]))).toBeNull();
  });

  it("is not said without a week, or by an answer kept from before", () => {
    expect(placeText(league([gone(17, null, true)]))).toBeNull();
    const old = { ...league([gone(17, 3, true)]), out: undefined };
    expect(placeText(old as unknown as Guillotine)).toBeNull();
  });

  it("belongs to a league still being played", () => {
    const out = league([gone(17, 3, true)]);
    expect(outOf(out)).toBe(out);
    expect(outOf({ ...out, over: true })).toBeNull();
    expect(outOf({ ...out, youAreOut: false })).toBeNull();
  });
});

describe("the card", () => {
  it("says the week, the place and who is left", () => {
    const out = league([gone(17, 12, true), ...earlier(11, 11)]);
    const onOpen = vi.fn();
    render(<KnockedOut week={12} league={out} onOpen={onOpen} />);
    expect(screen.getByRole("heading", { name: "Knocked out in week 12" })).toBeTruthy();
    expect(screen.getByText("6th of 17 teams")).toBeTruthy();
    expect(screen.getByRole("heading", { name: "Still in: 5 teams" })).toBeTruthy();
    expect(screen.getAllByRole("listitem")).toHaveLength(5);
    fireEvent.click(screen.getByRole("button", { name: "See the week 12 recap" }));
    expect(onOpen).toHaveBeenCalledWith("week-recap");
    expect(takeAskedWeek()).toBe(12);
    expect(takeAskedWeek()).toBeNull();
  });

  it("gives no week or place when the week wasn't said", () => {
    render(<KnockedOut week={null} league={league([gone(17, null, true)])} onOpen={vi.fn()} />);
    expect(screen.getByRole("heading", { name: "Your team is out" })).toBeTruthy();
    expect(screen.queryByText(/of 17 teams/)).toBeNull();
    expect(screen.queryByRole("button")).toBeNull();
  });
});
