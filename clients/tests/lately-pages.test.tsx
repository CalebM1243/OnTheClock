/** Search begins with the pages opened last, beside the players (issue #2228). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { Jump } from "../src/site/Jump";
import { rowsFor } from "../src/site/jump-players";
import {
  forgetPages,
  LATELY_PAGES_KEY,
  MOST_PAGES,
  openedPage,
  pagesLately,
} from "../src/site/lately-pages";
import { clearSavedLeague } from "../src/site/saved-league";

beforeEach(() => localStorage.clear());
afterEach(cleanup);

const rows = (typed: string, here: string | null = null) =>
  rowsFor({
    typed,
    here,
    grades: false,
    find: null,
    lately: [],
    pages: pagesLately(),
    store: localStorage,
  });

describe("the pages kept", () => {
  it("are newest first, each once and twelve at most", () => {
    for (let n = 1; n <= MOST_PAGES + 3; n += 1) openedPage(`/app/p${n}/`);
    openedPage("/app/p10/");
    expect(pagesLately().slice(0, 3)).toEqual(["/app/p10/", "/app/p15/", "/app/p14/"]);
    expect(pagesLately()).toHaveLength(MOST_PAGES);
  });

  it("are forgotten on sign-out and by Clear", () => {
    openedPage("/app/board/");
    clearSavedLeague(localStorage, null);
    expect(localStorage.getItem(LATELY_PAGES_KEY)).toBeNull();
    openedPage("/app/board/");
    forgetPages();
    expect(pagesLately()).toEqual([]);
  });

  it("does without a blocked, full or broken store", () => {
    const fail = (): never => {
      throw new Error("blocked");
    };
    const blocked = { getItem: fail, setItem: fail };
    openedPage("/app/board/", blocked);
    forgetPages(blocked);
    expect(pagesLately(blocked)).toEqual([]);
    for (const broken of ["{", "7", "null", "[3,{}]"]) {
      localStorage.setItem(LATELY_PAGES_KEY, broken);
      expect(pagesLately()).toEqual([]);
    }
  });
});

describe("what search shows", () => {
  it("begins with three pages, not the one you are on, and lists none twice", () => {
    for (const href of ["/app/board/", "/app/league/#odds", "/app/guide/", "/app/stats/"]) {
      openedPage(href);
    }
    openedPage("/app/nowhere/");
    const shown = rows("", "/app/stats/");
    expect(shown[0]?.head).toBe("Opened lately");
    expect(shown.slice(0, 3).map((row) => row.href)).toEqual([
      "/app/guide/",
      "/app/league/#odds",
      "/app/board/",
    ]);
    expect(shown[3]?.clear).toBe(true);
    expect(shown[4]?.head).toBe("Pages");
    const labels = shown.map((row) => row.label);
    expect(new Set(labels).size).toBe(labels.length);
  });

  it("puts what was opened lately first among equal fits", () => {
    expect(rows("p")[0]?.label).not.toBe("Practice");
    openedPage("/app/practice/");
    expect(rows("p")[0]?.label).toBe("Practice");
  });

  it("clears them from the box", () => {
    openedPage("/app/board/");
    openedPage("/app/guide/"); // the page the box is over, so not offered
    render(<Jump onGone={() => undefined} />);
    fireEvent.click(screen.getByRole("option", { name: /Clear opened lately/, hidden: true }));
    expect(pagesLately()).toEqual([]);
    expect(screen.queryByText("Opened lately")).toBeNull();
  });
});
