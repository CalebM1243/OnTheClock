import { cleanup, fireEvent, render } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { PlayerCell, PlayerPic, headUrl, letters, logoUrl } from "../src/ui/PlayerPic";
import { Pic, PicturesFrom } from "../src/ui/pics";
import { teamColor } from "../src/ui/team-colors";

afterEach(cleanup);

const JJ = { playerId: "6794", name: "Justin Jefferson", position: "WR", team: "MIN" };

describe("picture addresses", () => {
  it("asks Sleeper for his thumb and ESPN for the small size, never the full picture", () => {
    expect(headUrl("6794", "sleeper")).toBe(
      "https://sleepercdn.com/content/nfl/players/thumb/6794.jpg",
    );
    const m = headUrl("4262921", "espn");
    expect(m).toContain("/combiner/i?img=/i/headshots/nfl/players/full/4262921.png&w=96&h=70");
    expect(headUrl("4262921", "espn", "l")).toContain("w=176&h=128");
    expect(m).not.toMatch(/\/full\/4262921\.png$/);
  });

  it("lets a prefix choose the site, and refuses anything that is not a plain number", () => {
    expect(headUrl("espn:123", "sleeper")).toContain("espncdn.com");
    expect(headUrl("sleeper:123", "espn")).toContain("sleepercdn.com");
    for (const bad of ["", "abc", "../1", "1/2", "yahoo:5", "123456789012345"]) {
      expect(headUrl(bad, "sleeper")).toBe("");
    }
  });

  it("builds a team logo only from a plain team code", () => {
    expect(logoUrl("MIN")).toContain("/teamlogos/nfl/500/min.png&w=64&h=64");
    expect(logoUrl(null)).toBe("");
    expect(logoUrl("min/../x")).toBe("");
  });
});

describe("letters and colors", () => {
  it("takes first and last name, ignoring suffixes and marks", () => {
    expect(letters("Justin Jefferson")).toBe("JJ");
    expect(letters("Odell Beckham Jr.")).toBe("OB");
    expect(letters("Madonna")).toBe("M");
    expect(letters("")).toBe("?");
  });

  it("knows every team, old codes, and a neutral color for the rest", () => {
    expect(teamColor("JAC")).toEqual(teamColor("JAX"));
    expect(teamColor("WSH")).toEqual(teamColor("WAS"));
    expect(teamColor("PIT").ink).toBe("#1a1210");
    expect(teamColor("KC").ink).toBe("#ffffff");
    expect(teamColor(null).fill).toBe(teamColor("XXX").fill);
    expect(teamColor("constructor").fill).toBe(teamColor(null).fill);
  });
});

describe("PlayerPic", () => {
  it("is hidden from screen readers and has a face and a logo", () => {
    const { container } = render(<PlayerPic player={JJ} source="sleeper" />);
    expect(container.firstElementChild?.getAttribute("aria-hidden")).toBe("true");
    const imgs = container.querySelectorAll("img");
    expect(imgs).toHaveLength(2);
    for (const img of imgs) {
      expect(img.getAttribute("alt")).toBe("");
      expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
      expect(img.getAttribute("loading")).toBe("lazy");
    }
  });

  it("falls back to his letters when the face fails, keeping the box", () => {
    const { container } = render(<PlayerPic player={JJ} source="sleeper" />);
    fireEvent.error(container.querySelector(".op-head") as HTMLImageElement);
    expect(container.querySelector(".op-head")).toBeNull();
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
    expect(container.querySelector(".op-pic")).not.toBeNull();
  });

  it("drops the logo badge when the logo fails, and shows nothing for a dense row's badge", () => {
    const { container } = render(<PlayerPic player={JJ} source="sleeper" />);
    fireEvent.error(container.querySelector(".op-logo-img") as HTMLImageElement);
    expect(container.querySelector(".op-logo")).toBeNull();
    cleanup();
    const small = render(<PlayerPic player={JJ} source="sleeper" size="s" />);
    expect(small.container.querySelector(".op-logo")).toBeNull();
    expect(small.container.querySelector(".op-s")).not.toBeNull();
  });

  it("shows a defense as its whole logo, then its team code if that fails", () => {
    const def = { playerId: "MIN", name: "Minnesota Vikings", position: "DEF", team: "MIN" };
    const { container } = render(<PlayerPic player={def} source="sleeper" />);
    expect(container.querySelector(".op-big-logo")).not.toBeNull();
    expect(container.querySelector(".op-head")).toBeNull();
    fireEvent.error(container.querySelector(".op-big-logo") as HTMLImageElement);
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("MIN");
  });

  it("shows only letters for an id we cannot use", () => {
    const { container } = render(
      <PlayerPic player={{ ...JJ, playerId: "x", team: null }} source="sleeper" />,
    );
    expect(container.querySelectorAll("img")).toHaveLength(0);
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
  });

  it("tries a new face when the row is reused for another player", () => {
    const { container, rerender } = render(<PlayerPic player={JJ} source="sleeper" />);
    fireEvent.error(container.querySelector(".op-head") as HTMLImageElement);
    rerender(<PlayerPic player={{ ...JJ, playerId: "1", name: "Other Guy" }} source="sleeper" />);
    expect(container.querySelector(".op-head")?.getAttribute("src")).toContain("/1.jpg");
  });
});

describe("PlayerCell", () => {
  it("writes the name, position and team beside the picture", () => {
    const { container } = render(
      <PlayerCell player={JJ} source="sleeper" more={<span>40 pts</span>} />,
    );
    expect(container.querySelector(".op-name")?.textContent).toBe("Justin Jefferson");
    expect(container.querySelector(".op-meta")?.textContent).toBe("WRMIN40 pts");
    expect(container.textContent).not.toContain("JJ");
  });
});

describe("the trades page's Avatar", () => {
  it("asks ESPN for the small picture, not the 235 kB one, and Sleeper for its thumb", async () => {
    const { Avatar } = await import("../src/league/Avatars");
    const espn = render(
      <Avatar name="A B" photo="https://a.espncdn.com/i/headshots/nfl/players/full/4262921.png" />,
    );
    expect(espn.container.querySelector(".op-head")?.getAttribute("src")).toContain(
      "/combiner/i?img=/i/headshots/nfl/players/full/4262921.png&w=96",
    );
    cleanup();
    const other = render(<Avatar name="A B" photo="https://evil.example/x.png" />);
    expect(other.container.querySelectorAll("img")).toHaveLength(0);
    expect(other.container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("AB");
  });
});

describe("where nobody asked for pictures (the extension)", () => {
  it("asks no server for anything and shows only letters", () => {
    const { container } = render(<Pic player={JJ} />);
    expect(container.querySelectorAll("img")).toHaveLength(0);
    expect(container.querySelector(".op-letters")?.getAttribute("data-letters")).toBe("JJ");
  });

  it("asks for them once a page says which site its ids are from", () => {
    const { container } = render(
      <PicturesFrom platform="sleeper">
        <Pic player={JJ} />
      </PicturesFrom>,
    );
    expect(container.querySelectorAll("img")).toHaveLength(2);
  });
});
