/** Player news with its three views (issue #3008), and the old addresses that lead to them. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";

import { readPages } from "../scripts/pages.mjs";
import { withOnward } from "../scripts/search-head-plugin.mjs";
import { saveRemembered } from "../src/dashboard/remembered";
import { ENTRIES, matching } from "../src/everything/entries";
import { besidePages } from "../src/league/more-layout";
import { askedDepth, onward, sentOn } from "../src/site/opens";
import { TodayApp, type TodayProps } from "../src/today/TodayApp";

afterEach(cleanup);

const MOVES = {
  season: 2026,
  since: "2027-01-01",
  changes: [
    {
      day: "2027-01-03",
      playerId: "1",
      name: "Ray Mover",
      position: "K",
      before: "NYJ",
      after: "DAL",
      points: 12,
      targetShare: null,
      carryShare: null,
    },
  ],
};
const DEPTH = {
  since: "2027-01-01",
  changes: [
    {
      day: "2027-01-03",
      playerId: "2",
      name: "Deke Chart",
      position: "RB",
      club: "KC",
      wasClub: "DAL",
      before: 2,
      after: 1,
    },
  ],
};

function open(props: Partial<TodayProps>, status = 200) {
  const data = new Map<string, string>();
  const storage = {
    getItem: (key: string) => data.get(key) ?? null,
    setItem: (key: string, value: string) => void data.set(key, value),
    removeItem: (key: string) => void data.delete(key),
  };
  saveRemembered(storage, { token: "key", draftId: null, slots: {} });
  const asked: string[] = [];
  const fetch = (url: string) => {
    asked.push(new URL(url).pathname + new URL(url).search);
    const body = url.includes("/club-changes")
      ? MOVES
      : url.includes("/depth")
        ? DEPTH
        : url.includes("/api/v1/today")
          ? { today: "2027-01-04", days: 7, missing: [], rows: [] }
          : [];
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  render(
    <TodayApp
      serverUrl="https://x.test"
      storage={storage}
      fetch={fetch as TodayProps["fetch"]}
      {...props}
    />,
  );
  return { asked, data };
}

const link = (name: string): string | null =>
  screen.getByRole("link", { name }).getAttribute("href");

describe("the three views", () => {
  it("opens on all news, with the other two a link away and further back", async () => {
    const { asked } = open({});
    await screen.findByText(/Nothing new since/);
    expect(link("All news")).toBe("/app/today/");
    expect(screen.getByRole("link", { name: "All news" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(link("Moves")).toBe("/app/today/?view=moves");
    expect(link("Depth charts")).toBe("/app/today/?view=depth");
    expect(link("Moves further back")).toBe("/app/today/?view=moves");
    expect(link("Depth charts further back")).toBe("/app/today/?view=depth");
    expect(asked.some((u) => u.includes("club-changes"))).toBe(false);
  });

  it("shows the whole list of moves, without asking for the news", async () => {
    const { asked } = open({ view: "moves" });
    await screen.findByText("Ray Mover");
    screen.getByText("1 move.");
    fireEvent.change(screen.getByLabelText("Position"), { target: { value: "K" } });
    fireEvent.change(screen.getByLabelText("Club"), { target: { value: "NYJ" } });
    screen.getByText(/^1 move\./);
    expect(asked.some((u) => u.startsWith("/api/v1/today"))).toBe(false);
    expect(screen.queryByRole("link", { name: "Moves further back" })).toBeNull();
  });

  it("shows the depth charts with the team and days a team page asked for", async () => {
    const { asked } = open({ view: "depth", club: "KC", days: 30 });
    await screen.findByText("Deke Chart");
    expect(asked.some((u) => u.includes("days=30"))).toBe(true);
    expect(screen.getByLabelText<HTMLSelectElement>("Club").value).toBe("KC");
    expect(link("Who went where")).toBe("/app/today/?view=moves");
  });

  it("keeps the chosen team when it has no changes", async () => {
    open({ view: "depth", club: "SEA" });
    await screen.findByText("No changes match what you chose.");
    expect(screen.getByLabelText<HTMLSelectElement>("Club").value).toBe("SEA");
  });

  it.each(["moves", "depth"] as const)("asks for a sign-in when %s needs one", async (view) => {
    open({ view }, 401);
    expect(await screen.findByLabelText(/key/i)).toBeTruthy();
  });
});

describe("the old addresses", () => {
  const moves = "/app/today/?view=moves";
  const depth = "/app/today/?view=depth";

  it("leads to the view, carrying a team and days we know", () => {
    expect(onward(moves, "")).toBe(moves);
    expect(onward(depth, "?club=KC&days=30")).toBe(`${depth}&club=KC&days=30`);
    expect(onward(depth, "?club=%3Cx%3E&days=999")).toBe(depth);
    expect(onward(undefined, "?club=KC")).toBeNull();
    expect(onward("https://elsewhere.test/?view=moves", "")).toBeNull();
    expect(askedDepth("")).toEqual({ club: "", days: 60 });
  });

  it("replaces the address only when the page says it moved", () => {
    const replace = vi.fn();
    expect(sentOn({ opens: moves }, { search: "", replace })).toBe(true);
    expect(replace).toHaveBeenCalledWith(moves);
    expect(sentOn({ label: "Who went where" }, { search: "", replace })).toBe(false);
    expect(replace).toHaveBeenCalledTimes(1);
  });

  it("has a plain link for a browser with scripts off, only while the page has moved", () => {
    const page = { file: "moves/index.html", label: "Who went where", opens: moves };
    const html = "<body></body>";
    expect(withOnward(html, "/moves/index.html", [page])).toContain(
      `<a href="${moves}">Who went where</a>`,
    );
    expect(withOnward(html, "/moves/index.html", [{ file: page.file, label: page.label }])).toBe(
      html,
    );
  });

  it("is what the two old pages say about themselves", () => {
    const opens = Object.fromEntries(readPages().map((p) => [p.folder, p.opens]));
    expect(opens["moves"]).toBe(moves);
    expect(opens["depth-watch"]).toBe(depth);
    for (const main of ["moves", "depthwatch"]) {
      const code = readFileSync(resolve(__dirname, `../src/${main}/main.tsx`), "utf8");
      expect(code).toContain("!sentOn(PAGE)");
    }
  });
});

describe("the lists of pages", () => {
  it("still finds the old names, and lists neither beside Player news", () => {
    expect(matching("who went where").map((e) => e.href)).toContain("/app/moves/");
    expect(matching("depth chart watch").map((e) => e.href)).toContain("/app/depth-watch/");
    const listed = ENTRIES.filter((e) => !e.inside).map((e) => e.href);
    expect(listed).toContain("/app/today/");
    expect(listed).not.toContain("/app/moves/");
    expect(listed).not.toContain("/app/depth-watch/");
  });

  it("keeps a pinned old page under More", () => {
    const march = Date.parse("2027-03-20T12:00:00Z");
    expect(besidePages(march).map((p) => p.href)).not.toContain("/app/moves/");
    expect(besidePages(march, false, ["/app/moves/"]).map((p) => p.href)).toContain("/app/moves/");
  });

  it("never offers Player news and one of its views side by side", () => {
    for (const page of readPages()) {
      const related = page.related ?? [];
      const views = related.filter((a) => a === "/app/moves/" || a === "/app/depth-watch/");
      if (related.includes("/app/today/") || page.folder === "today")
        expect(views, page.folder).toEqual([]);
    }
  });
});
