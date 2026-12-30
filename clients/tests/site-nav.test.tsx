import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { PageHeader } from "../src/site/PageHeader";
import {
  ALL_PAGES,
  SITE_ACCOUNT,
  SITE_ALL,
  SITE_FOOTER,
  SITE_PAGES,
  SiteBar,
  SiteNav,
  sectionOf,
} from "../src/ui/SiteNav";

afterEach(cleanup);

describe("SiteNav", () => {
  it("never calls a place Results: that would mean last week's score (#1533)", () => {
    const labels = [...SITE_PAGES.map((s) => s.label), ...ALL_PAGES.map((p) => p.label)];
    expect(labels.filter((label) => /results/i.test(label))).toEqual([]);
  });

  it("has five links: League, Draft, Prep, Players, Guide", () => {
    expect(SITE_PAGES.map((s) => s.label)).toEqual(["League", "Draft", "Prep", "Players", "Guide"]);
    render(<SiteNav current={null} />);
    const links = screen.getAllByRole("link", { hidden: true });
    // The five page links, then Account set apart at the end.
    expect(links.map((a) => a.getAttribute("href"))).toEqual([
      ...SITE_PAGES.map((s) => s.href),
      SITE_ALL.href,
      SITE_ACCOUNT.href,
    ]);
    expect(links.filter((a) => a.getAttribute("aria-current") === "page")).toHaveLength(0);
  });

  it.each(
    ALL_PAGES.filter(
      (p) =>
        ![
          "dynasty",
          "draft-order",
          "scoring",
          "schedule",
          "leaders",
          "sample",
          "corrections",
          "career",
          "next-season",
          "playoff-pool",
          "nfl-playoffs",
          "standings",
          "survivor",
          "season-values",
          // How the advice did: a group of its own, and no place in the menu (#3154).
          "stats",
          "strategies",
          "rewind",
        ].includes(p.page),
    ).map((p) => p.page),
  )("from %s marks its own section", (current) => {
    render(<SiteNav current={current} />);
    const marked = screen
      .getAllByRole("link", { hidden: true })
      .filter((a) => a.getAttribute("aria-current") === "page");
    expect(marked).toHaveLength(1);
    expect(marked[0]?.getAttribute("href")).toBe(
      current === "account" ? SITE_ACCOUNT.href : sectionOf(current)?.href,
    );
  });

  it("is in no section on Dynasty or the draft order draw", () => {
    expect(sectionOf("dynasty")).toBeNull();
    expect(sectionOf("draft-order")).toBeNull();
    expect(sectionOf("scoring")).toBeNull();
    for (const page of ["leaders", "corrections", "career"] as const)
      expect(sectionOf(page)).toBeNull();
    expect(sectionOf("standings")).toBeNull();
    expect(sectionOf("survivor")).toBeNull();
    expect(sectionOf(null)).toBeNull();
  });

  it("lists every page once, all under /app/, each in one place", () => {
    const hrefs = ALL_PAGES.map((p) => p.href);
    expect(new Set(hrefs).size).toBe(hrefs.length);
    expect(hrefs.every((h) => h.startsWith("/app/") && h.endsWith("/"))).toBe(true);
    // Every footer page is a page of the site.
    for (const f of SITE_FOOTER.filter(
      (f) => !/account|all|guide|new|privacy|terms|problem/.test(f.href),
    ))
      expect(ALL_PAGES.find((p) => p.href === f.href)).toBeDefined();
    expect(SITE_PAGES.find((s) => s.label === "Prep")?.pages.map((p) => p.label)).toEqual([
      "Board",
      "Rookies",
      "Practice",
      "Keepers",
      "Scouting",
      "Sheet",
    ]);
    expect(SITE_PAGES.find((s) => s.label === "Players")?.pages).toEqual([
      { page: "today", href: "/app/today/", label: "News" },
      { page: "player-stats", href: "/app/player-stats/", label: "Stats" },
      { page: "injuries", href: "/app/injuries/", label: "Injuries" },
      { page: "trending", href: "/app/trending/", label: "Trending" },
      { page: "rankings", href: "/app/rankings/", label: "Rankings" },
      { page: "teams", href: "/app/teams/", label: "Teams" },
    ]);
    // Out of the menu, still a group: its pages link to each other (#3154).
    expect(SITE_PAGES.some((s) => s.label === "How it did")).toBe(false);
    expect(sectionOf("stats")?.pages.map((p) => p.label)).toEqual([
      "How it did",
      "Strategies",
      "Your past draft",
    ]);
  });
});

describe("PageHeader", () => {
  it("titles a page with its own name and shows the row with its page marked", () => {
    render(<PageHeader page="keepers" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Keepers");
    const row = screen.getByRole("navigation", { name: "Prep pages" });
    const links = [...row.querySelectorAll("a")];
    expect(links.map((a) => a.textContent)).toEqual([
      "Board",
      "Rookies",
      "Practice",
      "Keepers",
      "Scouting",
      "Sheet",
    ]);
    expect(links.filter((a) => a.getAttribute("aria-current") === "page")).toHaveLength(1);
    expect(links.find((a) => a.getAttribute("aria-current") === "page")?.textContent).toBe(
      "Keepers",
    );
    // The menu marks the section.
    const menu = screen.getByRole("navigation", { name: "Handcuff pages" });
    expect(menu.querySelector('[aria-current="page"]')?.textContent).toBe("Prep");
  });

  it.each([
    ["today", "Player news", "News"],
    ["player-stats", "Player stats", "Stats"],
    ["injuries", "Practice report", "Injuries"],
    ["trending", "Trending", "Trending"],
    ["rankings", "Rankings", "Rankings"],
    ["teams", "Depth charts", "Teams"],
  ])("marks %s in the row of Players and keeps its own title", (page, heading, link) => {
    render(<PageHeader page={page} heading={heading} />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe(heading);
    const row = screen.getByRole("navigation", { name: "Players pages" });
    expect(row.querySelector('[aria-current="page"]')?.textContent).toBe(link);
    const menu = screen.getByRole("navigation", { name: "Handcuff pages" });
    expect(menu.querySelector('[aria-current="page"]')?.textContent).toBe("Players");
  });

  it("keeps the row of How it did, with nothing marked in the menu", () => {
    render(<PageHeader page="rewind" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Your past draft");
    const row = screen.getByRole("navigation", { name: "How it did pages" });
    expect(row.querySelector('[aria-current="page"]')?.textContent).toBe("Your past draft");
    const menu = screen.getByRole("navigation", { name: "Handcuff pages" });
    expect(menu.querySelector('[aria-current="page"]')).toBeNull();
  });

  it("has no row for a single-page section or a footer page, and uses its own title", () => {
    render(<PageHeader page="dynasty" heading="Dynasty trades" />);
    expect(screen.getByRole("heading", { level: 1 }).textContent).toBe("Dynasty trades");
    expect(screen.queryByRole("navigation", { name: /pages$/ })?.getAttribute("aria-label")).toBe(
      "Handcuff pages",
    );
  });
});

describe("the phone's bar", () => {
  const at = (path: string) => {
    history.replaceState(null, "", path);
    render(<SiteBar />);
    return screen.getByRole("navigation", { name: "Handcuff places" });
  };

  it("has five places, Account in Guide's", () => {
    const bar = at("/app/");
    expect([...bar.querySelectorAll("a")].map((a) => a.textContent)).toEqual([
      "League",
      "Draft",
      "Prep",
      "Players",
      "Account",
    ]);
  });

  it.each([
    ["/app/", "Draft"],
    ["/app/league/", "League"],
    ["/app/keepers/", "Prep"],
    ["/app/today/", "Players"],
    ["/app/player-stats/", "Players"],
    ["/app/injuries/", "Players"],
    ["/app/trending/", "Players"],
    ["/app/rankings/", "Players"],
    ["/app/teams/", "Players"],
    ["/app/account/", "Account"],
  ])("marks where %s is", (path, label) => {
    const bar = at(path);
    const marked = bar.querySelectorAll('[aria-current="page"]');
    expect([...marked].map((a) => a.textContent)).toEqual([label]);
  });

  it.each(["/app/guide/", "/app/dynasty/", "/app/stats/", "/app/rewind/"])(
    "marks nothing on %s",
    (path) => {
      expect(at(path).querySelector('[aria-current="page"]')).toBeNull();
    },
  );
});

describe("an upright phone's header", () => {
  const drawn = (page: Parameters<typeof PageHeader>[0]["page"], heading?: string | null) => {
    render(<PageHeader page={page} {...(heading === undefined ? {} : { heading })} />);
    const header = document.querySelector(".ots-header");
    const found = {
      here:
        header?.hasAttribute("data-here") === true
          ? (header.querySelector(".ots-here")?.textContent ?? "")
          : null,
      said: document.querySelector(".ots-title")?.hasAttribute("data-said"),
    };
    cleanup();
    return found;
  };

  it("names the section, and the page isn't named again where the header or the row does", () => {
    expect(drawn("practice")).toEqual({ here: "Prep", said: true });
    expect(drawn("panel", "Draft")).toEqual({ here: "Draft", said: true });
    expect(drawn("stats")).toEqual({ here: "How it did", said: true });
    expect(drawn("account", "Account")).toEqual({ here: "Account", said: true });
    expect(drawn("strategies", "Which draft strategies work?")).toEqual({
      here: "How it did",
      said: false,
    });
  });

  it("counts the row's link as saying a title that ends with it", () => {
    // "Sheet" is marked in the row right above: "Cheat sheet" under it says it twice.
    expect(drawn("cheatsheet", "Cheat sheet")).toEqual({ here: "Prep", said: true });
    expect(drawn("cheatsheet", "Your sheets")).toEqual({ here: "Prep", said: false });
  });

  it("says League until a league's own name takes the place, and other pages keep our name", () => {
    expect(drawn("league", null).here).toBe("League");
    expect(drawn(null, "Get the Chrome extension")).toEqual({ here: null, said: false });
    expect(drawn("guide", null).here).toBeNull();
  });
});
