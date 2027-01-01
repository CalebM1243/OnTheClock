import { cleanup, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { espnPictures, faceIds } from "../src/extension/espn-pictures";
import { PictureAddressesContext, PlayerPic, type PicPlayer } from "../src/ui/PlayerPic";

const espn = (id: number, fullName: string, defaultPositionId: number, proTeamId: number) => ({
  id,
  fullName,
  defaultPositionId,
  proTeamId,
});
const LIST = [
  espn(11, "Amon-Ra St. Brown", 3, 8),
  { player: espn(12, "Marvin Harrison Jr.", 3, 22) },
  espn(13, "Sam Twin", 2, 1),
  espn(14, "Sam Twin", 2, 1),
  espn(15, "Terry McLaurin", 3, 28),
  espn(-16008, "Lions D/ST", 16, 8),
  espn(16, "No Club", 2, 0),
  "junk",
  null,
];
const player = (name: string, position: string, team: string | null): PicPlayer => ({
  playerId: "sleeper:999",
  name,
  position,
  team,
});

afterEach(cleanup);

describe("ESPN faces for the panel's players (#2810)", () => {
  const pictures = espnPictures(() => LIST);

  it.each([
    ["Amon-Ra St. Brown", "WR", "DET", "full/11.png"],
    ["Marvin Harrison", "WR", "ARI", "full/12.png"],
    ["Terry McLaurin", "WR", "WAS", "full/15.png"],
  ])("finds %s by name, position and club", (name, position, team, part) => {
    const url = pictures.head(player(name, position, team), "m");
    expect(url).toContain(part);
    expect(url.startsWith("https://a.espncdn.com/")).toBe(true);
  });

  it.each([
    ["Sam Twin", "RB", "ATL"], // two of him
    ["Amon-Ra St. Brown", "WR", "GB"], // a changed club
    ["Lions D/ST", "DEF", "DET"], // a defense's picture is its logo
    ["Nobody Here", "QB", "BUF"],
    ["No Club", "RB", null],
  ])("leaves %s his letters", (name, position, team) => {
    expect(pictures.head(player(name, position, team), "m")).toBe("");
  });

  it("reads a list that arrives later", () => {
    let list: unknown[] = [];
    const late = espnPictures(() => list);
    expect(late.head(player("Amon-Ra St. Brown", "WR", "DET"), "m")).toBe("");
    list = LIST;
    expect(late.head(player("Amon-Ra St. Brown", "WR", "DET"), "m")).toContain("11.png");
    expect(faceIds(LIST).size).toBe(3);
  });

  it("draws his face and logo, and a defense's logo, though the panel names no site", () => {
    const sources = (who: PicPlayer) =>
      [
        ...render(
          <PictureAddressesContext.Provider value={pictures}>
            <PlayerPic player={who} source="none" />
          </PictureAddressesContext.Provider>,
        ).container.querySelectorAll("img"),
      ].map((img) => img.getAttribute("src"));
    expect(sources(player("Terry McLaurin", "WR", "WAS"))).toEqual([
      expect.stringContaining("full/15.png"),
      expect.stringContaining("teamlogos/nfl/500/wsh.png"),
    ]);
    cleanup();
    expect(sources(player("Lions D/ST", "DEF", "DET"))).toEqual([
      expect.stringContaining("teamlogos/nfl/500/det.png"),
    ]);
  });
});
