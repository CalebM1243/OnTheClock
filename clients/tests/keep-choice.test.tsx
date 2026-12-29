/** The kept choices (issue #2984): good, unknown and damaged values, and storage that throws. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { keptFilters, NO_FILTERS } from "../src/board/filters";
import { keptChoices } from "../src/league/kept-choices";
import {
  inAddress,
  keepChoice,
  keptChoice,
  oneOf,
  shortText,
  upTo,
  useKept,
} from "../src/site/keep-choice";
import { CHOICES_KEY, clearSavedLeague, FORGOTTEN_KEY } from "../src/site/saved-league";
import { sidesIn } from "../src/tradechart/TradeChartApp";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  localStorage.removeItem(FORGOTTEN_KEY);
});

const position = oneOf<string>("all", "RB", "WR");
const read = (): string => keptChoice("list.position", position, "all");

describe("a kept choice", () => {
  it("is found again, and each under its own name", () => {
    keepChoice("list.position", "RB");
    keepChoice("list.rows", 100);
    expect(read()).toBe("RB");
    expect(keptChoice("list.rows", upTo(500), 50)).toBe(100);
  });

  it("gives the ordinary start when the value makes no sense", () => {
    expect(read()).toBe("all");
    for (const value of ["QB", 3, null, ["RB"]]) {
      keepChoice("list.position", value);
      expect(read()).toBe("all");
    }
    for (const value of [-1, 1.5, 501, "100"]) {
      keepChoice("list.rows", value);
      expect(keptChoice("list.rows", upTo(500), 50)).toBe(50);
    }
    expect(shortText("x".repeat(81))).toBeUndefined();
  });

  it.each(["{", "null", "[1]", '{"at":"","chosen":7}', '"RB"'])("survives %s kept", (damaged) => {
    sessionStorage.setItem(CHOICES_KEY, damaged);
    expect(read()).toBe("all");
    keepChoice("list.position", "WR");
    expect(read()).toBe("WR");
  });

  it("does without storage that throws", () => {
    const blocked = () => {
      throw new Error("blocked");
    };
    vi.stubGlobal("sessionStorage", { getItem: blocked, setItem: blocked, removeItem: blocked });
    expect(() => keepChoice("list.position", "RB")).not.toThrow();
    expect(read()).toBe("all");
  });

  it("is gone once signed out, here or in another tab", () => {
    keepChoice("list.position", "RB");
    clearSavedLeague(localStorage, null);
    expect(sessionStorage.getItem(CHOICES_KEY)).toBeNull();
    keepChoice("list.position", "RB");
    localStorage.setItem(FORGOTTEN_KEY, "9"); // another tab signed out
    expect(read()).toBe("all");
  });

  it("starts a component where it was left", () => {
    function List() {
      const [at, setAt] = useKept("list.position", position, "all");
      return <button onClick={() => setAt((was) => (was === "all" ? "RB" : "WR"))}>{at}</button>;
    }
    const first = render(<List />);
    fireEvent.click(screen.getByRole("button"));
    first.unmount();
    render(<List />);
    expect(screen.getByRole("button").textContent).toBe("RB");
  });
});

describe("the address", () => {
  it("takes a choice in place, keeping the rest and the view after #", () => {
    history.replaceState(null, "", "/app/schedule/?clubs=mine#team/BUF");
    const before = history.length;
    inAddress({ weeks: "playoffs" });
    expect(location.search).toBe("?clubs=mine&weeks=playoffs");
    inAddress({ weeks: null, clubs: null });
    expect(location.search).toBe("");
    expect(location.hash).toBe("#team/BUF");
    expect(history.length).toBe(before);
  });

  it("names the two sides of a trade, leaving out what makes no sense", () => {
    expect(sidesIn("?give=1,2,2,%3Cb%3E&get=2,3")).toEqual({ give: ["1", "2"], get: ["3"] });
    expect(sidesIn("?give=1,2,3,4,5,6").give).toHaveLength(5);
    expect(sidesIn("")).toEqual({ give: [], get: [] });
  });
});

describe("kept choices of All players", () => {
  const chosen = {
    position: null,
    freeOnly: true,
    over: "1",
    sort: "name",
    show: "points",
    picked: true,
    flipped: false,
    all: false,
  };

  it("come back whole, with All as a position", () => {
    expect(keptChoices(chosen)).toEqual(chosen);
    expect(keptChoices({ ...chosen, position: "RB" })?.position).toBe("RB");
  });

  it("are not read when any part makes no sense", () => {
    const { position: _, ...missing } = chosen;
    for (const damaged of [null, missing, { ...chosen, sort: "x" }, { ...chosen, over: "9" }]) {
      expect(keptChoices(damaged)).toBeUndefined();
    }
  });
});

describe("a kept filter", () => {
  it("comes back whole or not at all", () => {
    const chosen = { ...NO_FILTERS, rookies: true, club: "BUF", tags: ["target", "none"] };
    expect(keptFilters(chosen)).toEqual(chosen);
    for (const damaged of [null, {}, { ...chosen, tags: ["x"] }, { ...chosen, hurt: "all" }]) {
      expect(keptFilters(damaged)).toBeUndefined();
    }
  });
});
