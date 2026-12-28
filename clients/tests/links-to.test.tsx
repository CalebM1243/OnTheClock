/**
 * The links offered where a question comes up (#2535), and a check that no page is left
 * with none.
 */
import { existsSync, readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { RAIN_NOTE, RainNote } from "../src/league/counted";
import { askedDraft } from "../src/hindsight/HindsightApp";
import * as links from "../src/site/links-to";

afterEach(cleanup);

describe("the addresses", () => {
  it("fill in what the page reads", () => {
    expect(links.defensesAhead("K")).toBe("/app/streamers/?position=K");
    expect(links.compareMore(["4046", "6794"])).toBe("/app/start/?players=4046.6794");
    expect(links.howLong("knee", "RB")).toBe("/app/how-long-out/?part=knee&position=RB");
    expect(links.bestDraft()).toBe("/app/hindsight/");
    const espn = links.bestDraft({ leagueId: "123", season: 2026 });
    expect(askedDraft(espn.slice(espn.indexOf("?")))).toMatchObject({
      site: "espn",
      draftId: "123",
      season: "2026",
    });
  });

  it("makes the rain note the way to the weather", () => {
    render(<RainNote players={[{ rain: true, projected: 1, injury: null }]} />);
    expect(screen.getByRole("link", { name: RAIN_NOTE }).getAttribute("href")).toBe(
      links.GAME_WEATHER,
    );
  });
});

/** Pages nothing else links to, each with why. */
const NOT_YET: Readonly<Record<string, string>> = {
  corrections: "found by search; PR 2291's list of every page will link it",
  season: "found by search; PR 2291's list of every page will link it",
  touchdowns: "found by search; PR 2291's list of every page will link it",
  guillotine: "found by search and the guide",
  offenses: "linked from the list of every page (/app/everything/) and search",
  survivor: "linked from the list of every page (/app/everything/) and search",
  "trade-chart": "linked from the list of every page (/app/everything/) and search",
  milestones: "linked from the list of every page (/app/everything/) and search",
  "near-the-goal": "linked from the list of every page (/app/everything/) and search",
};

const source = resolve("src");

function files(folder: string): string[] {
  return readdirSync(folder, { withFileTypes: true }).flatMap((entry) => {
    const path = join(folder, entry.name);
    if (entry.isDirectory()) return files(path);
    return /\.(tsx?|html)$/.test(entry.name) ? [path] : [];
  });
}

/** The pages only search knows: neither in the menu nor in the footer. */
function unlisted(): string[] {
  const pages = join(source, "dashboard");
  return readdirSync(pages).filter((folder) => {
    const file = join(pages, folder, "page.json");
    if (!existsSync(file)) return false;
    const page = JSON.parse(readFileSync(file, "utf8")) as { menu: unknown; footer: unknown };
    const menu = page.menu as { section: string | null } | null;
    return (menu === null || menu.section === null) && page.footer === null;
  });
}

describe("every page has a link from another page", () => {
  // The guide lists pages for reading, and a page's own folder does not count.
  const all = files(source)
    .filter((path) => !path.includes(join("dashboard", "guide")))
    .map((path) => ({ path, text: readFileSync(path, "utf8") }));

  it.each(unlisted().filter((page) => NOT_YET[page] === undefined))("%s", (page) => {
    const own = [join(source, page), join(source, "dashboard", page)];
    const from = all.filter(
      (file) =>
        !own.some((folder) => file.path.startsWith(folder + "/")) &&
        // By its whole address, or from a sibling page as "../try/" or "try/".
        new RegExp(`(/app/|["'](\\.\\./)?)${page}/`).test(file.text),
    );
    expect(from.length, `nothing links to /app/${page}/`).toBeGreaterThan(0);
  });
});
