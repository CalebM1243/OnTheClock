/** Each League page's own "See also" (issue #2957). */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LIST } from "../src/site/league-list-rows";
import { META } from "../src/site/league-meta-rows";
import { LEAGUE_RELATED } from "../src/site/league-related-rows";
import { RELATED } from "../src/site/page-related-rows";
import { SeeAlso } from "../src/site/SeeAlso";

afterEach(cleanup);

const ids = Object.values(META).map((p) => p.id);
const tabs = ["week", "lineup", "waivers", "trade"];
const same = (id: string): string => [...(LEAGUE_RELATED[id] ?? [])].sort().join();

describe("the League pages' own lists", () => {
  it("give every page two or three that exist, never itself", () => {
    for (const id of ids) {
      const related = LEAGUE_RELATED[id] ?? [];
      expect([2, 3], id).toContain(related.length);
      expect(new Set(related).size, id).toBe(related.length);
      expect(related, id).not.toContain(id);
      for (const to of related) {
        const there = to.startsWith("/")
          ? RELATED.some(([href]) => href === to)
          : ids.includes(to) || tabs.includes(to);
        expect(there, `${id}: ${to}`).toBe(true);
      }
    }
  });

  it("differ between neighbors under More", () => {
    for (const group of ["now", "race", "back"]) {
      const listed = LIST.filter(([, g]) => g === group).map(([page]) => META[page]!.id);
      listed.slice(1).forEach((id, i) => expect(same(id), id).not.toBe(same(listed[i]!)));
    }
  });
});

describe("See also on a League page", () => {
  const foot = (view: string, has: readonly string[], open = vi.fn()) => (
    <SeeAlso
      address="/app/league/"
      view={view}
      league={{ label: (id) => (has.includes(id) ? (META[id]?.label ?? id) : null), open }}
    />
  );
  const offered = (): (string | null)[] => {
    const nav = screen.queryByRole("navigation", { name: "See also" });
    return nav === null ? [] : [...nav.querySelectorAll("a, button")].map((e) => e.textContent);
  };

  it("opens a League page in place", () => {
    const open = vi.fn();
    render(foot("standings", ids, open));
    expect(offered().length).toBe(3);
    fireEvent.click(screen.getByRole("button", { name: META.luck!.label }));
    expect(open).toHaveBeenCalledWith("luck");
  });

  it("leaves out a page this league doesn't have, and follows the open page", () => {
    const { rerender } = render(foot("standings", ["luck"]));
    expect(offered()).toEqual([META.luck!.label]);
    rerender(foot("standings", []));
    expect(offered()).toEqual([]);
    rerender(foot("weeks-ahead", ["waivers"]));
    expect(offered()).toEqual(["waivers"]);
  });
});
