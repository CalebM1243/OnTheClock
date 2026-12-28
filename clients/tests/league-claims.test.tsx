/** The league's waiver results page (issue #2203), on a made-up league. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { ClaimedOut, ClaimsNightOut } from "../src/core/api.gen";
import { ClaimsView } from "../src/league/ClaimsNight";
import { highlights, otherText, wonText } from "../src/league/claims-words";
import { loadClaims } from "../src/league/claims-load";

afterEach(cleanup);

const player = (playerId: string, name: string) => ({
  playerId,
  name,
  position: "RB",
  team: "KC",
});

const claimed = (id: string, name: string, more: Partial<ClaimedOut> = {}): ClaimedOut => ({
  player: player(id, name),
  winner: 1,
  bid: 3,
  dropped: null,
  others: [],
  wouldHaveWon: null,
  ...more,
});

const NIGHT: ClaimsNightOut = {
  week: 2,
  currentWeek: 3,
  bids: true,
  myTeam: 2,
  teamNames: { "1": "Mud Hens", "2": "Night Owls" },
  runs: [
    {
      ranAt: "2026-09-16T08:00:00Z",
      players: [
        claimed("100", "Ray Alpha", {
          bid: 27,
          dropped: player("900", "Old Back"),
          others: [
            { team: 2, bid: 27, reason: "order", note: null },
            { team: 3, bid: 12, reason: "outbid", note: null },
            { team: 4, bid: 41, reason: "other", note: "Roster full." },
          ],
          wouldHaveWon: 28,
        }),
        claimed("200", "Lee Bravo"),
      ],
      money: [
        { team: 2, left: 90 },
        { team: 1, left: 73 },
      ],
    },
  ],
};

describe("the waiver results page", () => {
  it("leads with the largest bid and the most wanted player", () => {
    expect(highlights(NIGHT).map((h) => [h.title, h.words])).toEqual([
      ["Largest bid", "Mud Hens got him for $27"],
      ["Most wanted", "4 teams wanted him. Mud Hens got him for $27."],
    ]);
  });

  it("says nothing is most wanted when nobody had company", () => {
    const [run] = NIGHT.runs;
    const alone = { ...NIGHT, runs: [{ ...run!, players: [claimed("200", "Lee Bravo")] }] };
    expect(highlights(alone).map((h) => h.title)).toEqual(["Largest bid"]);
  });

  it("says each claim in words", () => {
    const [top] = NIGHT.runs[0]!.players;
    expect(top!.others.map((o) => otherText(NIGHT, o))).toEqual([
      "Night Owls (you): $27, same bid, the order in line decided",
      "Team 3: $12",
      "Team 4: $41. Roster full.",
    ]);
    const line = { team: 3, bid: null, reason: "order", note: null };
    expect(otherText(NIGHT, line)).toBe("Team 3, later in line");
    expect(wonText(NIGHT, claimed("1", "A", { winner: null, bid: null }))).toBe("Nobody got him");
  });

  it("shows the run, what you would have needed and the money left", () => {
    render(<ClaimsView night={NIGHT} onWeek={() => undefined} />);
    expect(screen.getByRole("heading", { level: 2, name: "Week 2" })).toBeTruthy();
    expect(screen.getByText("You would have won with $28.")).toBeTruthy();
    expect(screen.getByText("Money left after this run")).toBeTruthy();
    expect(screen.getByText("$73")).toBeTruthy();
  });

  it("steps to the weeks beside this one, and no further than the current one", () => {
    const asked: number[] = [];
    render(<ClaimsView night={NIGHT} onWeek={(week) => asked.push(week)} />);
    fireEvent.click(screen.getByRole("button", { name: "Week 1" }));
    fireEvent.click(screen.getByRole("button", { name: "Week 3" }));
    expect(asked).toEqual([1, 3]);
    cleanup();
    render(<ClaimsView night={{ ...NIGHT, week: 3, runs: [] }} onWeek={() => undefined} />);
    expect(screen.queryByRole("button", { name: "Week 4" })).toBeNull();
    expect(screen.getByText("Nobody put in a claim this week.")).toBeTruthy();
  });

  it("asks for the week, and reads its answers", async () => {
    const asked: string[] = [];
    const answer = (body: unknown, week: number | null, status = 200) =>
      loadClaims(
        (url) => {
          asked.push(url);
          return Promise.resolve(new Response(JSON.stringify(body), { status }));
        },
        "https://otc.test",
        "key",
        "1180000000000000777",
        week,
        "me",
      );
    expect((await answer(NIGHT, null)).kind).toBe("ok");
    expect((await answer({}, 2)).kind).toBe("problem");
    const base = "https://otc.test/api/v1/sleeper/leagues/1180000000000000777/claims?user=me";
    expect(asked).toEqual([base, `${base}&week=2`]);
    const early = { detail: "no week of this league has been played yet" };
    expect((await answer(early, null, 409)).kind).toBe("stale");
  });
});
