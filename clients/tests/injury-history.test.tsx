import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { InjuryHistory, InjurySeason } from "../src/core/api.gen";
import {
  historyLine,
  historyPath,
  InjuryBoth,
  InjuryPast,
  seasonWords,
  type HurtPlace,
} from "../src/player/InjuryHistory";

afterEach(cleanup);

const season = (year: number, over: Partial<InjurySeason> = {}): InjurySeason => ({
  year,
  weeks: "PPPPHBHPPPPPPPPPPP",
  games: 17,
  hurt: 2,
  other: 0,
  injuries: [{ injury: "Hamstring", firstWeek: 5, lastWeek: 7 }],
  ...over,
});

const history = (over: Partial<InjuryHistory> = {}): InjuryHistory => ({
  playerId: "1",
  seasons: [season(2025), season(2024, { hurt: 1 })],
  newPlayer: false,
  ...over,
});

const at = (body: unknown, status = 200): HurtPlace => ({
  fetch: () => Promise.resolve(new Response(JSON.stringify(body), { status })),
  serverUrl: "https://server.test",
  token: "t",
  platform: "sleeper",
  leagueId: "",
});

describe("injury history", () => {
  it("says the games missed hurt in one line", () => {
    expect(historyLine(history())).toBe("Missed 3 of 34 games hurt in two seasons");
    expect(historyLine(history({ seasons: [season(2025, { hurt: 0 })] }))).toBe(
      "Missed none of 17 games hurt in one season",
    );
    expect(historyLine(history({ seasons: [], newPlayer: true }))).toBe("No NFL seasons yet.");
  });

  it("keeps a missed game with no injury apart", () => {
    expect(seasonWords(season(2025))).toBe("missed 2 hurt (hamstring, weeks 5-7)");
    const odd = season(2025, {
      hurt: 1,
      other: 3,
      injuries: [{ injury: "Not named", firstWeek: 9, lastWeek: 9 }],
    });
    expect(seasonWords(odd)).toBe(
      "missed 1 hurt (injury not named, week 9). missed 3, reason not known",
    );
    expect(seasonWords(season(2025, { hurt: 0, injuries: [] }))).toBe("missed none");
  });

  it("asks by whose number the id is", () => {
    const espn: HurtPlace = { ...at(null), platform: "espn", leagueId: "7" };
    expect(historyPath(espn, "9")).toBe("/api/v1/players/9/injury-history?platform=espn");
    expect(historyPath({ ...espn, leagueId: "" }, "9")).toBe("/api/v1/players/9/injury-history");
    expect(historyPath({ ...espn, leagueId: "" }, "sleeper:9")).toBe(
      "/api/v1/players/9/injury-history",
    );
  });

  it("opens to a row a season with a square a week", async () => {
    const view = render(<InjuryPast at={at(history())} playerId="1" />);
    fireEvent.click(await screen.findByText("Missed 3 of 34 games hurt in two seasons"));
    expect(view.container.querySelectorAll("li")).toHaveLength(2);
    expect(view.container.querySelectorAll("li:first-child i")).toHaveLength(18);
    expect(view.container.textContent).toContain("Past injuries say little about next season.");
  });

  it.each([
    ["nothing is known", { playerId: "1", seasons: [], newPlayer: false }, 200],
    ["the server has no such thing", { detail: "no" }, 404],
    ["the answer is odd", { seasons: "x" }, 200],
  ])("says nothing when %s", async (_, body, status) => {
    let asked = false;
    const place = at(body, status);
    const view = render(
      <InjuryPast
        at={{
          ...place,
          fetch: (...args) => {
            asked = true;
            return place.fetch(...args);
          },
        }}
        playerId="1"
      />,
    );
    await waitFor(() => expect(asked).toBe(true));
    await new Promise((done) => setTimeout(done, 10));
    expect(view.container.textContent).toBe("");
  });

  it("gives each of two compared players the same line", async () => {
    render(<InjuryBoth at={at(history())} ids={["1", "2"]} names={["Ann", "Bo"]} />);
    expect(await screen.findAllByText(/Missed 3 of 34 games hurt/)).toHaveLength(2);
  });
});
