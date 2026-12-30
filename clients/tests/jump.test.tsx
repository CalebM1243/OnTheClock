import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { parseDeepLink } from "../src/league/deep-link";
import { meta } from "../src/league/more-meta";
import { MORE_GROUPS } from "../src/league/tabs";
import { ICON_NAMES } from "../src/site/Icon";
import { Jump, moved, showJump } from "../src/site/Jump";
import { PLACES, find, listed, playerPlace } from "../src/site/jump-list";
import { asksForJump, watchJumpKeys } from "../src/site/jump-open";
import { ALL_PAGES } from "../src/ui/SiteNav";

const names = (typed: string): readonly string[] => find(typed).map((place) => place.label);

beforeEach(() => {
  localStorage.clear();
  document.documentElement.removeAttribute("data-theme");
});
afterEach(() => {
  cleanup();
  document.body.replaceChildren();
});

describe("the places search knows", () => {
  it("has every page of the site and every League tab, each once", () => {
    const labels = PLACES.map((place) => place.label);
    expect(new Set(labels).size).toBe(labels.length);
    for (const page of ALL_PAGES) {
      if (page.page === "league") continue;
      expect(PLACES.some((place) => place.href === page.href)).toBe(true);
    }
    for (const tab of ["This week", "Lineup", "Waivers", "Trades", "Your leagues"]) {
      expect(labels).toContain(tab);
    }
  });

  it("only names League addresses the League page opens", () => {
    const league = PLACES.filter((place) => place.href?.startsWith("/app/league/#"));
    // Every League tab under More is found, so none is added without a way to search for it.
    // (Not a total: a total breaks main when two pull requests each add one.)
    const named = new Set(league.map((place) => place.href));
    for (const { items } of MORE_GROUPS) {
      for (const { tab } of items) expect(named).toContain(`/app/league/#${tab.id}`);
    }
    for (const place of league) {
      const hash = place.href?.slice("/app/league/".length) ?? "";
      expect(parseDeepLink(hash)?.tab).toBe(hash.slice(1));
    }
  });

  it("goes somewhere or does something, with a drawing that exists", () => {
    for (const place of PLACES) {
      expect((place.href === undefined) !== (place.act === undefined)).toBe(true);
      expect(ICON_NAMES).toContain(place.icon);
    }
  });
});

describe("a League address", () => {
  it("may name a page under More that every league has", () => {
    expect(parseDeepLink("#odds")?.tab).toBe("odds");
    expect(parseDeepLink("#week")?.tab).toBe("week");
    expect(parseDeepLink(`#${meta("story").id}`)?.tab).toBe("week-recap");
    expect(parseDeepLink(`#${meta("draft").id}/sleeper/123456789012345678/casey`)).toEqual({
      tab: "draft",
      platform: "sleeper",
      leagueId: "123456789012345678",
      username: "casey",
    });
  });

  it("never names a page only some leagues have, or anything unknown", () => {
    expect(parseDeepLink(`#${meta("who").id}`)).toBeNull();
    expect(parseDeepLink(`#${meta("roster").id}`)).toBeNull();
    expect(parseDeepLink("#more")).toBeNull();
    expect(parseDeepLink("#constructor")).toBeNull();
    expect(parseDeepLink("")).toBeNull();
  });
});

describe("finding a place", () => {
  it("shows everything before anything is typed", () => {
    expect(find("")).toBe(PLACES);
    expect(find("  ")).toBe(PLACES);
  });

  it("puts a name that starts with the letters first", () => {
    expect(names("li")[0]).toBe("Lineup");
    expect(names("tr")[0]).toBe("Trades");
    expect(names("wai")).toEqual(["Waivers", "Waiver results"]);
    expect(names("board")[0]).toBe("Board");
  });

  it("finds a place by the other words people use for it", () => {
    expect(names("standings")).toEqual(["Standings", "NFL standings"]);
    expect(names("strongest")).toEqual(["Power rankings"]);
    expect(names("pickups")).toContain("Waivers");
    expect(names("mock")).toEqual(["Practice", "Monday mock"]);
    expect(names("start sit")).toEqual(["Lineup", "Who should I start?"]);
    expect(names("sign out")).toEqual(["Account"]);
    expect(names("bug")).toEqual(["Report a problem"]);
    expect(names("night")).toEqual(["Dark colors"]);
  });

  it("finds the newer pages and parts of pages", () => {
    expect(names("bye")).toEqual(["Weeks ahead", "NFL teams", "NFL schedule"]);
    expect(names("your players")[0]).toBe("Your players");
    expect(names("bracket")).toEqual(["Playoff odds", "Playoffs"]);
    expect(names("movers")).toEqual(["Dynasty movers"]);
    expect(names("messages")).toEqual(["Your messages"]);
    expect(names("handcuffs")).toEqual(["Handcuffs"]);
    expect(names("guillotine")).toEqual(["Guillotine calculator"]);
  });

  it("shows the places that fit the most words, in any case", () => {
    expect(names("PLAYOFF odds")).toEqual(["Playoff odds"]);
    expect(names("playoff zebra")[0]).toBe("Playoff odds");
    expect(names("zzz")).toEqual([]);
    expect(names("<script>")).toEqual([]);
  });
});

describe("the keys that ask for search", () => {
  const key = (init: KeyboardEventInit, on: Element = document.body): KeyboardEvent => {
    const event = new KeyboardEvent("keydown", { bubbles: true, ...init });
    Object.defineProperty(event, "target", { value: on });
    return event;
  };

  it("are Ctrl or Cmd with K anywhere, and a slash where nothing is typed", () => {
    const field = document.createElement("input");
    expect(asksForJump(key({ key: "k", ctrlKey: true }))).toBe(true);
    expect(asksForJump(key({ key: "K", metaKey: true }, field))).toBe(true);
    expect(asksForJump(key({ key: "/" }))).toBe(true);
    expect(asksForJump(key({ key: "/" }, field))).toBe(false);
    expect(asksForJump(key({ key: "k" }))).toBe(false);
    expect(asksForJump(key({ key: "k", ctrlKey: true, altKey: true }))).toBe(false);
    expect(asksForJump(key({ key: "/", ctrlKey: true }))).toBe(false);
  });

  it("stops listening when asked", () => {
    const heard: string[] = [];
    const page = {
      addEventListener: (type: string) => heard.push(`on ${type}`),
      removeEventListener: (type: string) => heard.push(`off ${type}`),
    } as unknown as Window;
    watchJumpKeys(page)();
    expect(heard).toEqual(["on keydown", "off keydown"]);
  });
});

describe("the search box", () => {
  const open = () => {
    const gone = vi.fn();
    const view = render(<Jump onGone={gone} />);
    const field = view.getByRole("combobox") as HTMLInputElement;
    const marked = (): string | null =>
      view.container.querySelector('[aria-selected="true"] b')?.textContent ?? null;
    return { view, field, gone, marked };
  };

  it("moves through a list with the arrow keys and wraps", () => {
    expect(moved("ArrowDown", 0, 3)).toBe(1);
    expect(moved("ArrowDown", 2, 3)).toBe(0);
    expect(moved("ArrowUp", 0, 3)).toBe(2);
    expect(moved("Home", 2, 3)).toBe(0);
    expect(moved("End", 0, 3)).toBe(2);
    expect(moved("a", 0, 3)).toBeNull();
    expect(moved("ArrowDown", 0, 0)).toBeNull();
  });

  it("marks the first place, tells screen readers which, and follows the keys", () => {
    const { field, marked, view } = open();
    expect(view.getAllByRole("option").length).toBe(PLACES.length);
    expect(marked()).toBe("This week");
    expect(field.getAttribute("aria-activedescendant")).toBe("ot-jump-0");
    fireEvent.keyDown(field, { key: "ArrowDown" });
    expect(marked()).toBe("Lineup");
    expect(field.getAttribute("aria-activedescendant")).toBe("ot-jump-1");
    fireEvent.keyDown(field, { key: "ArrowUp" });
    fireEvent.keyDown(field, { key: "ArrowUp" });
    expect(marked()).toBe(PLACES.at(-1)?.label);
  });

  it("narrows as you type and starts again at the top", () => {
    const { field, marked, view } = open();
    fireEvent.keyDown(field, { key: "ArrowDown" });
    fireEvent.input(field, { target: { value: "tra" } });
    expect(marked()).toBe("Trades");
    const rows = view.getAllByRole("option");
    expect(rows.length).toBeLessThan(12);
    expect(rows.at(-1)?.textContent).toContain("Look up \u201ctra\u201d");
  });

  it("says so when nothing fits, and Enter then does nothing", () => {
    const { field, gone, view } = open();
    fireEvent.input(field, { target: { value: "9" } });
    expect(view.getByRole("status").textContent).toContain("Nothing by that name");
    expect(field.hasAttribute("aria-activedescendant")).toBe(false);
    fireEvent.keyDown(field, { key: "Enter" });
    expect(gone).not.toHaveBeenCalled();
  });

  it("does what a place does on Enter or a click, and closes", () => {
    const first = open();
    fireEvent.input(first.field, { target: { value: "light" } });
    fireEvent.keyDown(first.field, { key: "Enter" });
    expect(document.documentElement.getAttribute("data-theme")).toBe("light");
    expect(first.gone).toHaveBeenCalledTimes(1);
    cleanup();
    const second = open();
    fireEvent.input(second.field, { target: { value: "dark" } });
    fireEvent.click(second.view.getAllByRole("option")[0] as HTMLElement);
    expect(document.documentElement.getAttribute("data-theme")).toBe("dark");
    expect(second.gone).toHaveBeenCalledTimes(1);
  });

  it("closes on Escape and on a click on the shade, not on a click inside", () => {
    const { gone, view, field } = open();
    const box = view.container.querySelector("dialog") as HTMLDialogElement;
    fireEvent.click(field);
    expect(gone).not.toHaveBeenCalled();
    fireEvent(box, new Event("cancel", { cancelable: true }));
    expect(gone).toHaveBeenCalledTimes(1);
    fireEvent.click(box);
    expect(gone).toHaveBeenCalledTimes(2);
    fireEvent.click(view.getByRole("button", { name: "Close search", hidden: true }));
    expect(gone).toHaveBeenCalledTimes(3);
  });

  it("opens once over the page, and gives the focus back when it goes", () => {
    const button = document.createElement("button");
    document.body.append(button);
    button.focus();
    showJump();
    showJump();
    expect(document.querySelectorAll("dialog.ot-jump").length).toBe(1);
    const box = document.querySelector("dialog.ot-jump") as HTMLDialogElement;
    fireEvent(box, new Event("cancel", { cancelable: true }));
    expect(document.querySelector("dialog.ot-jump")).toBeNull();
    expect(document.activeElement).toBe(button);
  });
});

describe("a player's name in search", () => {
  it("offers to look the name up once two letters are typed, after every place", () => {
    expect(playerPlace("j")).toBeNull();
    expect(playerPlace("42")).toBeNull();
    expect(playerPlace("x".repeat(81))).toBeNull();
    expect(listed("")).toEqual(PLACES);
    const rows = listed("  ja'marr   chase ");
    expect(rows.length).toBe(1);
    expect(rows[0]?.label).toBe("Look up \u201cja'marr chase\u201d");
    expect(rows[0]?.where).toBe("Player in your league");
    expect(listed("line").at(0)?.label).toBe("Lineup");
    expect(listed("line").at(-1)?.label).toBe("Look up \u201cline\u201d");
  });

  it("names an address the League page opens on Waivers, with the name", () => {
    const href = playerPlace("A.J. Brown / jr")?.href ?? "";
    expect(href.startsWith("/app/league/#player/")).toBe(true);
    expect(parseDeepLink(href.slice(href.indexOf("#")))).toEqual({
      tab: "waivers",
      platform: null,
      leagueId: null,
      username: null,
      find: "A.J. Brown / jr",
    });
  });

  it("takes no address that is not one name", () => {
    expect(parseDeepLink("#player")).toBeNull();
    expect(parseDeepLink("#player/")).toBeNull();
    expect(parseDeepLink("#player/%20")).toBeNull();
    expect(parseDeepLink("#player/%E0%A4%A")).toBeNull();
    expect(parseDeepLink("#player/a/b")).toBeNull();
    expect(parseDeepLink(`#player/${"x".repeat(81)}`)).toBeNull();
  });

  it("goes there on Enter when only the look-up fits", () => {
    const assign = vi.fn();
    vi.stubGlobal("location", { assign });
    const view = render(<Jump onGone={() => undefined} />);
    const field = view.getByRole("combobox");
    fireEvent.input(field, { target: { value: "gainwell" } });
    fireEvent.keyDown(field, { key: "Enter" });
    expect(assign).toHaveBeenCalledWith("/app/league/#player/gainwell");
    vi.unstubAllGlobals();
  });
});

describe("grading a draft in search", () => {
  it("is listed only where the server does it", () => {
    const has = (grades: boolean) =>
      listed("grade", grades).some((place) => place.href === "/app/grade/");
    expect(has(false)).toBe(false);
    expect(has(true)).toBe(true);
  });
});

describe("the link to Everything (#2820)", () => {
  const link = (): HTMLAnchorElement | null => document.querySelector("a.ot-jump-all");
  afterEach(() => history.replaceState(null, "", "/"));

  it("stands over the rows until something is typed, and is not one of them", () => {
    render(<Jump onGone={vi.fn()} />);
    expect(link()?.getAttribute("href")).toBe("/app/all/");
    expect(link()?.textContent).toBe("EverythingEvery page in one place");
    expect(link()?.closest('[role="listbox"]')).toBeNull();
    const field = document.querySelector("input") as HTMLInputElement;
    fireEvent.input(field, { target: { value: "li" } });
    expect(link()).toBeNull();
    fireEvent.input(field, { target: { value: "" } });
    expect(link()).not.toBeNull();
  });

  it("is left out on Everything itself", () => {
    history.replaceState(null, "", "/app/all/");
    render(<Jump onGone={vi.fn()} />);
    expect(link()).toBeNull();
  });

  it("closes search as it goes", async () => {
    const gone = vi.fn();
    render(<Jump onGone={gone} />);
    link()!.addEventListener("click", (event) => event.preventDefault());
    fireEvent.click(link()!);
    await vi.waitFor(() => expect(gone).toHaveBeenCalled());
  });
});
