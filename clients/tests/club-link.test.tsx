/** Every NFL club's name or logo opens its page (#2271). */
import { readFileSync, readdirSync } from "node:fs";

import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { ClubLink, CLUB_LINK_CSS } from "../src/site/ClubLink";

afterEach(cleanup);

const SRC = `${process.cwd()}/src`;
/** What it looks like in the source to draw a club: its logo, or its code or name as text. */
const DRAWS = /logoUrl\(|<ClubLogo|clubName\(|\{(?:game|club)\.(?:away|home|team)\}|>\{team\}</;

/** Files that draw a club and need no link, and why. */
const NO_LINK: Readonly<Record<string, string>> = {
  "offenses/Chart.tsx": "a club's mark on the chart is tapped to choose it",
  "survivor/Grid.tsx": "a 44px tap target would widen the fixed first column on a phone",
  "streamers/StreamersApp.tsx":
    "a 44px tap target beside the logo cuts short names on a narrow phone",
  "schedule/Grid.tsx": "every club stands inside a link to its own weeks on this page",
  "nflplayoffs/BracketView.tsx": "each club is inside the row that opens its game",
  "picks/PicksApp.tsx": "each club in a game is the button that picks it",
  "teams/ClubLogo.tsx": "the picture itself; whoever places it links it",
  "teams/TeamList.tsx": "every logo stands inside the club's own link",
  "teams/FreeWork.tsx": "every logo stands inside its row's link to the club",
  "teams/TeamPage.tsx": "the club's own page",
  "site/tv-sound.tsx": "the club is read aloud, not drawn",
  "ui/PlayerPic.tsx": "a player's face, in a row that opens the player",
  "ui/DraftBoard.tsx": "a pick's cell, which is about the player",
  "host/ClubMark.tsx": "a logo in a pick's cell, where a tap changes the pick",
  "ui/PlayerMeta.tsx": "a player's second line, in a row that opens the player",
};

const sources = (): string[] =>
  (readdirSync(SRC, { recursive: true }) as string[]).filter(
    (file) => file.endsWith(".tsx") && !file.startsWith("extension"),
  );

describe("an NFL club's name", () => {
  it("is a link everywhere a club is drawn, short of the listed reasons", () => {
    const drawn = sources().filter((file) => DRAWS.test(readFileSync(`${SRC}/${file}`, "utf8")));
    const bare = drawn.filter(
      (file) => !(file in NO_LINK) && !readFileSync(`${SRC}/${file}`, "utf8").includes("<ClubLink"),
    );
    expect(bare).toEqual([]);
    expect(Object.keys(NO_LINK).filter((file) => !drawn.includes(file))).toEqual([]);
  });

  it("opens the club's page and says its whole name, old codes included", () => {
    render(
      <>
        <ClubLink code="KC">KC</ClubLink>
        <ClubLink code="OAK">OAK</ClubLink>
        <ClubLink code="FA">free agent</ClubLink>
      </>,
    );
    const link = (name: string): string | null =>
      screen.getByRole("link", { name }).getAttribute("href");
    expect(link("KC, Kansas City Chiefs")).toBe("/app/teams/#team/KC");
    expect(link("OAK, Las Vegas Raiders")).toBe("/app/teams/#team/LV");
    expect(screen.getAllByRole("link")).toHaveLength(2);
    expect(screen.getByText("free agent")).toBeTruthy();
  });

  it("has a finger's width to touch", () => {
    expect(CLUB_LINK_CSS).toContain("min-width: 44px; min-height: 44px;");
  });
});
