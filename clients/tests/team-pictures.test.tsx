/** Fantasy teams' own pictures (issue #1454): only trusted addresses, and letters until a
 * picture has loaded or whenever it can't. */
import { cleanup, fireEvent, render, waitFor } from "@testing-library/preact";
import { renderHook } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { espnPicture, teamPictureUrl } from "../src/core/team-pictures";
import { pictureMap, useTeamPictures } from "../src/league/team-pictures";
import { savePlatform, type LeagueFetch } from "../src/league/load";
import { ESPN_CHOICE_KEY } from "../src/league/load";
import { TeamPictures } from "../src/site/team-pictures";
import { TeamDisc } from "../src/site/TeamDisc";

afterEach(cleanup);

const STOCK = "https://g.espncdn.com/lm-static/logo-packs/core/Pets_1-ESPN/pets-07.svg";

describe("which addresses are loaded", () => {
  it.each([STOCK, "https://a.espncdn.com/i/teamlogos/nfl/500/kc.png"])("takes %s", (url) => {
    expect(espnPicture(url)).toBe(url);
  });

  it.each([
    undefined,
    7,
    "",
    "https://example.com/me.png",
    "http://g.espncdn.com/lm-static/logo-packs/a.svg",
    "https://g.espncdn.com.evil.test/lm-static/logo-packs/a.svg",
    "https://g.espncdn.com@evil.test/lm-static/logo-packs/a.svg",
    "https://g.espncdn.com/lm-static/logo-packs/../../x.svg",
    "https://g.espncdn.com/lm-static/logo-packs/a.svg?to=https://evil.test",
    "https://g.espncdn.com/lm-static/logo-packs/a.svg\n",
    "https://g.espncdn.com/elsewhere/a.svg",
    "data:image/png;base64,AAAA",
    "javascript:alert(1)",
    `https://g.espncdn.com/lm-static/logo-packs/${"a".repeat(200)}.svg`,
  ])("drops %s", (url) => {
    expect(espnPicture(url)).toBeNull();
  });

  it("builds Sleeper's addresses from an id or an uploaded file", () => {
    expect(teamPictureUrl("sleeper", "nfl_sf")).toBe(
      "https://sleepercdn.com/avatars/thumbs/nfl_sf",
    );
    expect(teamPictureUrl("sleeper", "uploads/a-1.jpg")).toBe(
      "https://sleepercdn.com/uploads/a-1.jpg",
    );
    for (const bad of ["../x", "a/b", STOCK, "uploads/../x.jpg", "data:x", "", 4]) {
      expect(teamPictureUrl("sleeper", bad), String(bad)).toBeNull();
    }
  });

  it("maps team numbers and leaves odd ones out", () => {
    expect([...pictureMap("sleeper", { "3": "abc", x: "abc", "4": "../x" })]).toEqual([
      [3, "https://sleepercdn.com/avatars/thumbs/abc"],
    ]);
    for (const odd of [undefined, null, 4, "x"]) expect(pictureMap("sleeper", odd).size).toBe(0);
  });
});

describe("the disc", () => {
  const disc = (pictures: ReadonlyMap<number, string>, plain = false) =>
    render(
      <TeamPictures.Provider value={pictures}>
        <TeamDisc team={3} name="Sunday Scaries" plain={plain} />
      </TeamPictures.Provider>,
    ).container.querySelector(".ots-team") as HTMLElement;

  it("keeps its letters, and shows the picture once it has loaded", () => {
    const shown = disc(new Map([[3, STOCK]]));
    const img = shown.querySelector("img") as HTMLImageElement;
    expect(shown.dataset.letters).toBe("SS");
    expect(img.getAttribute("src")).toBe(STOCK);
    expect(img.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(img.getAttribute("loading")).toBe("lazy");
    expect(img.hasAttribute("data-shown")).toBe(false);
    fireEvent.load(img);
    expect(img.hasAttribute("data-shown")).toBe(true);
  });

  it("is the letters alone when the picture fails", () => {
    const shown = disc(new Map([[3, STOCK]]));
    fireEvent.error(shown.querySelector("img") as HTMLImageElement);
    expect(shown.querySelector("img")).toBeNull();
    expect(shown.dataset.letters).toBe("SS");
  });

  it.each([
    ["no picture", new Map<number, string>(), false],
    ["a number that isn't a team", new Map([[3, STOCK]]), true],
  ])("is the letters alone with %s", (_, pictures, plain) => {
    expect(disc(pictures, plain).querySelector("img")).toBeNull();
  });
});

describe("reading the league's pictures", () => {
  class Store {
    readonly data = new Map<string, string>();
    getItem(key: string): string | null {
      return this.data.get(key) ?? null;
    }
    setItem(key: string, value: string): void {
      this.data.set(key, value);
    }
  }
  const answers =
    (status: number, body: unknown, urls: string[] = []): LeagueFetch =>
    (url) => {
      urls.push(url);
      return Promise.resolve({ status, json: () => Promise.resolve(body) });
    };
  const read = (fetch: LeagueFetch, platform: "sleeper" | "espn", store = new Store()) => {
    const props = { serverUrl: "https://x.test", storage: store, fetch };
    return renderHook(() => useTeamPictures(props, "t", platform, "123", 0)).result;
  };

  it("asks for a Sleeper league's own", async () => {
    const urls: string[] = [];
    const result = read(answers(200, { pictures: { "1": "abc" } }, urls), "sleeper");
    await waitFor(() => expect(result.current.size).toBe(1));
    expect(urls).toEqual(["https://x.test/api/v1/sleeper/leagues/123/pictures"]);
  });

  it.each([404, 500])("has none when the answer is %i", async (status) => {
    const urls: string[] = [];
    const result = read(answers(status, {}, urls), "sleeper");
    await waitFor(() => expect(urls).toHaveLength(1));
    expect(result.current.size).toBe(0);
  });

  it("takes the chosen ESPN league's from the list", async () => {
    const store = new Store();
    savePlatform(store, "espn");
    store.setItem(ESPN_CHOICE_KEY, "2");
    const league = (leagueId: string, pictures: object) => ({
      leagueId,
      season: 2027,
      readAt: "",
      pictures,
    });
    const result = read(
      answers(200, [league("1", {}), league("2", { "4": STOCK })]),
      "espn",
      store,
    );
    await waitFor(() => expect(result.current.get(4)).toBe(STOCK));
  });
});
