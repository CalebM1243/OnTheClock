/** Search begins with what was opened last (issue #2228). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { Jump } from "../src/site/Jump";
import { groups, latelyPlaces } from "../src/site/jump-list";
import {
  forgetLately,
  KEPT_MOST,
  LATELY_KEY,
  lately,
  openedPage,
  openedPlayer,
} from "../src/site/lately-opened";
import { clearSavedLeague } from "../src/site/saved-league";

beforeEach(() => localStorage.clear());
afterEach(cleanup);

const player = (n: number) => ({
  playerId: String(n),
  name: `Player ${n}`,
  position: "WR",
  team: "KC",
});
const names = (): readonly string[] => lately().players.map((p) => p.name);
const options = (): readonly string[] =>
  screen.getAllByRole("option").map((o) => o.querySelector("b")?.textContent ?? "");

describe("what is kept", () => {
  it("is newest first, each once and twelve at most", () => {
    for (let n = 1; n <= KEPT_MOST + 3; n += 1) openedPlayer(player(n));
    openedPlayer(player(10));
    expect(names().slice(0, 3)).toEqual(["Player 10", "Player 15", "Player 14"]);
    expect(names()).toHaveLength(KEPT_MOST);
    expect(new Set(names()).size).toBe(KEPT_MOST);
    openedPage("/app/board/");
    openedPage("/app/guide/");
    openedPage("/app/board/");
    expect(lately().pages).toEqual(["/app/board/", "/app/guide/"]);
  });

  it("is forgotten on sign-out and by Clear", () => {
    openedPlayer(player(1));
    clearSavedLeague(localStorage, null);
    expect(localStorage.getItem(LATELY_KEY)).toBeNull();
    openedPlayer(player(1));
    forgetLately();
    expect(names()).toEqual([]);
  });

  it("does without a blocked, full or broken store", () => {
    const fail = (): never => {
      throw new Error("blocked");
    };
    const blocked = { getItem: fail, setItem: fail, removeItem: fail };
    openedPlayer(player(1), blocked);
    openedPage("/app/board/", blocked);
    forgetLately(blocked);
    expect(lately(blocked)).toEqual({ players: [], pages: [] });
    for (const broken of ["{", "7", "null", '{"players":[3,{"name":"x"}],"pages":{}}']) {
      localStorage.setItem(LATELY_KEY, broken);
      expect(lately()).toEqual({ players: [], pages: [] });
    }
  });
});

describe("what search shows", () => {
  const opened = (here: string | null = null) => latelyPlaces(lately(), here);

  it("begins with five players and three pages, then the rest, none twice", () => {
    for (let n = 1; n <= 8; n += 1) openedPlayer(player(n));
    for (const href of ["/app/board/", "/app/league/#odds", "/app/guide/", "/app/stats/"]) {
      openedPage(href);
    }
    openedPage("/app/nowhere/");
    const shown = groups("", opened("/app/stats/"));
    expect(shown.map((g) => g.title)).toEqual([
      "Players you opened",
      "Pages you opened",
      "Everywhere",
    ]);
    expect(shown[0]?.places.map((p) => p.label)[0]).toBe("Player 8");
    expect(shown[0]?.places).toHaveLength(5);
    expect(shown[1]?.places.map((p) => p.href)).toEqual([
      "/app/guide/",
      "/app/league/#odds",
      "/app/board/",
    ]);
    const all = shown.flatMap((g) => g.places.map((p) => p.label));
    expect(new Set(all).size).toBe(all.length);
  });

  it("puts what was opened lately first among equal fits", () => {
    expect(groups("p", opened())[0]?.places[0]?.label).not.toBe("Practice");
    openedPage("/app/practice/");
    expect(groups("p", opened())[0]?.places[0]?.label).toBe("Practice");
    openedPlayer(player(3));
    expect(groups("player 3", opened())[0]?.places[0]?.label).toBe("Player 3");
  });

  it("reaches the first player with the arrows and clears from the box", () => {
    openedPlayer(player(1));
    openedPlayer(player(2));
    render(<Jump onGone={() => undefined} />);
    expect(options().slice(0, 2)).toEqual(["Player 2", "Player 1"]);
    const input = screen.getByRole("combobox");
    expect(input.getAttribute("aria-activedescendant")).toBe("ot-jump-0");
    fireEvent.keyDown(input, { key: "ArrowDown" });
    expect(screen.getAllByRole("option")[1]?.getAttribute("aria-selected")).toBe("true");
    expect(screen.getByRole("group", { name: "Players you opened", hidden: true })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear what you opened", hidden: true }));
    expect(options()[0]).toBe("This week");
    expect(names()).toEqual([]);
  });
});
