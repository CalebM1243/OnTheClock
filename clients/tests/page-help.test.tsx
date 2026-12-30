/**
 * Every page explains itself: a new page or League tab fails here until it has a help file
 * of at most 90 words (site/PageHelp.tsx).
 */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { MAIN_TABS } from "../src/league/tabs";
import { MORE } from "../src/league/more-meta";
import { HELP_LABEL, HelpButton, useHelp } from "../src/site/help-button";
import { HELP_FILES, HELP_PARTS, helpKey, loadHelp, showHelp } from "../src/site/PageHelp";
import { ALL_PAGES } from "../src/ui/SiteNav";

afterEach(() => {
  cleanup();
  document.body.replaceChildren();
});

const PAGES = [
  ...ALL_PAGES.filter((p) => p.page !== "guide" && p.page !== "league").map((p) =>
    p.page === "panel"
      ? "dashboard"
      : p.page === "draft-order"
        ? "order"
        : p.page === "player-stats"
          ? "playerstats"
          : p.page,
  ),
  "guillotine",
  "handcuffs",
  // Pages kept out of the menu's list.
  "outlook",
  "injuries",
  "preseason",
  "today",
  "roles",
  "tradecheck",
  "tradechart",
  "start",
  "sunday",
  "host",
  "hindsight",
  "picks",
  "everything",
  "draftclass",
  "milestones",
  "steady",
  "record",
  "season",
  "yearbook",
  "near-the-goal",
  "offenses",
  "with-without",
  "seasons",
  "ages",
  "rounds",
  "this-or-that",
  "whoisit",
  "past-year",
  "away",
  "monday",
  "timeout",
  "sundayplan",
  "teamnames",
  "touchdowns",
  "streamers",
  ...MAIN_TABS.map((tab) => `league/${tab.id}`),
  "league/leagues",
  "league/your-players",
  ...Object.values(MORE).map((page) => `league/${page.id}`),
];

describe("page help", () => {
  it("has a file for every page and League tab, and none left over", () => {
    expect(Object.keys(HELP_FILES).map(helpKey).sort()).toEqual([...PAGES].sort());
  });

  it.each(PAGES)("keeps %s short and whole", async (key) => {
    const help = await loadHelp(key);
    expect(Object.keys(help ?? {}).sort()).toEqual(
      ["href", "name", ...HELP_PARTS.map(([part]) => part)].sort(),
    );
    const words = HELP_PARTS.map(([part]) => help?.[part])
      .join(" ")
      .split(/\s+/);
    expect(words.length).toBeLessThanOrEqual(90);
  });

  it("opens from the question mark, closes, and gives focus back", async () => {
    function Page() {
      useHelp("board");
      return <HelpButton />;
    }
    render(<Page />);
    const button = await screen.findByRole("button", { name: HELP_LABEL });
    button.focus();
    button.click();
    await vi.waitFor(() => screen.getByRole("dialog"));
    screen.getByText("How to read it");
    screen.getByRole("button", { name: "Close" }).click();
    await vi.waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(document.activeElement).toBe(button);
  });

  it("opens nothing for a page without words", async () => {
    await showHelp("nothing");
    expect(screen.queryByRole("dialog")).toBeNull();
  });
});
