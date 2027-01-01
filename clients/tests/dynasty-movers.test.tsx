import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { DynastyTradeValues, DynastyValuedPlayer } from "../src/core/api.gen";
import { loadLine, type DynastyFetch } from "../src/dynasty/load";
import { Move } from "../src/dynasty/Move";
import { countingText, EACH_WAY, movers, Movers } from "../src/dynasty/Movers";
import { corners, dayText } from "../src/dynasty/ValueLine";
import { viewOfHash } from "../src/dynasty/views";

afterEach(cleanup);

function player(
  id: string,
  change?: DynastyValuedPlayer["change"],
  place = 1,
): DynastyValuedPlayer {
  return {
    playerId: id,
    name: `Player ${id}`,
    position: "WR",
    team: "KC",
    place,
    value: 100,
    ...(change === undefined ? {} : { change }),
  };
}

function values(players: DynastyValuedPlayer[], over: Partial<DynastyTradeValues> = {}) {
  return {
    format: "1qb" as const,
    season: "2027",
    horizon: 3,
    teams: 12,
    fittedOn: "x",
    players,
    picks: [],
    margins: [],
    evenLead: 0.1,
    changeDays: 30,
    countingSince: "2026-12-28",
    ...over,
  } satisfies DynastyTradeValues;
}

const LINE = {
  playerId: "a",
  format: "1qb",
  points: [
    { day: "2026-12-28", value: 80, place: 20 },
    { day: "2027-01-27", value: 110, place: 9 },
  ],
};

function server(status = 200, body: unknown = LINE) {
  const urls: string[] = [];
  const fetch: DynastyFetch = (url) => {
    urls.push(url);
    return Promise.resolve({ status, json: () => Promise.resolve(body) });
  };
  return { urls, server: { serverUrl: "https://x.test", token: "k", fetch } };
}

describe("a player's move", () => {
  it.each([
    [{ places: 6, value: 9 }, "Up 6"],
    [{ places: -4, value: -3 }, "Down 4"],
    [{ places: 3, value: 1 }, "Up 3"],
    [{ new: true, places: null, value: null }, "New"],
  ])("says %o as %s", (change, words) => {
    const { container } = render(<Move player={player("a", change)} />);
    expect(container.textContent?.replace(/[↑↓] /, "")).toBe(words);
  });

  it.each([undefined, { places: 2, value: 1 }, { places: -2, value: -1 }, { places: 0, value: 0 }])(
    "says nothing for %o",
    (change) => {
      expect(render(<Move player={player("a", change)} />).container.textContent).toBe("");
    },
  );
});

describe("the movers", () => {
  const many = Array.from({ length: 30 }, (_, i) =>
    player(`p${i}`, { places: i % 2 === 0 ? i + 3 : -(i + 3), value: i % 2 === 0 ? i : -i }),
  );

  it("are ten each way, the biggest value first", () => {
    const up = movers(many, 1);
    const down = movers(many, -1);
    expect(up).toHaveLength(EACH_WAY);
    expect(up[0]?.playerId).toBe("p28");
    expect(down).toHaveLength(EACH_WAY);
    expect(down[0]?.playerId).toBe("p29");
  });

  it("leave out small moves and new players", () => {
    const some = [
      player("a", { places: 2, value: 40 }),
      player("b", { new: true, places: null, value: null }),
    ];
    expect(movers(some, 1)).toEqual([]);
    expect(movers(some, -1)).toEqual([]);
  });

  it("are not shown before a week is counted", () => {
    const { server: s } = server();
    const uncounted: DynastyTradeValues = (({ changeDays: _, ...rest }) => rest)(values([]));
    const { container } = render(<Movers values={uncounted} server={s} />);
    expect(container.textContent).toContain(
      "We started counting on December 28. The first moves show on January 4.",
    );
    expect(countingText(undefined)).toBe("We aren't counting moves yet.");
    expect(dayText("2027-01-04")).toBe("January 4");
  });

  it("list both ways, saying when one is empty", () => {
    const { server: s } = server();
    render(<Movers values={values([player("a", { places: 5, value: 9 })])} server={s} />);
    const rising = screen.getByRole("region", { name: "Rising" });
    expect(within(rising).getByText("Player a")).toBeTruthy();
    expect(within(rising).getByText("Over the last 30 days, biggest value first.")).toBeTruthy();
    const falling = screen.getByRole("region", { name: "Falling" });
    expect(within(falling).getByText("Nobody moved down much.")).toBeTruthy();
  });

  it("opens a row to the player's line and closes it", async () => {
    const { urls, server: s } = server();
    render(<Movers values={values([player("a", { places: 11, value: 30 })])} server={s} />);
    expect(urls).toEqual([]);
    const button = screen.getByRole("button", { name: "Line for Player a" });
    fireEvent.click(button);
    expect(
      await screen.findByText(
        /December 28: place 20, value 80\. January 27\s*: place 9, value 110\./,
      ),
    ).toBeTruthy();
    expect(urls).toEqual(["https://x.test/api/v1/dynasty/values/a/history?format=1qb"]);
    fireEvent.click(button);
    expect(screen.queryByText(/place 20/)).toBeNull();
  });

  it("says when there are too few days, or the line can't be read, and tries again", async () => {
    const short = server(200, { ...LINE, points: LINE.points.slice(0, 1) });
    render(
      <Movers values={values([player("a", { places: 5, value: 1 })])} server={short.server} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Line for Player a" }));
    expect(await screen.findByText("Not enough days yet to draw his line.")).toBeTruthy();
    cleanup();
    const broken = server(500);
    render(
      <Movers values={values([player("a", { places: 5, value: 1 })])} server={broken.server} />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Line for Player a" }));
    fireEvent.click(await screen.findByRole("button", { name: "Try again" }));
    await waitFor(() => expect(broken.urls).toHaveLength(2));
  });
});

describe("the line and its address", () => {
  it("draws low values low and high values high", () => {
    const [a, b] = corners(LINE.points).split(" ");
    expect(a).toBe("3.0,45.0");
    expect(b).toBe("237.0,3.0");
    expect(corners([{ day: "x", value: 5, place: 1 }])).toBe("3.0,45.0");
  });

  it("reads an odd answer as a problem", async () => {
    const { server: s } = server(200, { nothing: true });
    expect((await loadLine(s.fetch, s.serverUrl, s.token, "a", "sf")).kind).toBe("problem");
  });

  it("opens Movers from its address", () => {
    expect(viewOfHash("#movers")).toBe("movers");
    expect(viewOfHash("#trade")).toBe("trade");
    expect(viewOfHash("#nope")).toBe("values");
    expect(viewOfHash("")).toBe("values");
  });
});
