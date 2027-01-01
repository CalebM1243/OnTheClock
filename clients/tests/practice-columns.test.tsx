/** A wide list of players says their bye, the chance they last, and their star (#2806). */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import { PlayerList } from "../src/practice/Board";
import type { PracticePlayer } from "../src/practice/load";
import type { Columns } from "../src/practice/Wide";
import { ByesContext } from "../src/ui/MyTeam";
import { StarContext, TagsContext } from "../src/ui/tags";

afterEach(cleanup);

const players: PracticePlayer[] = [
  { playerId: "100", name: "First Man", position: "RB", nflTeam: "KC", adp: 9 },
  { playerId: "101", name: "Second Man", position: "WR", nflTeam: null, adp: 14 },
];
const chances = { label: "9.02", picksMade: 30, byId: new Map([["100", 0.62]]) };

function list(columns: Columns | undefined) {
  return render(
    <ByesContext.Provider value={{ season: "2026", byes: { KC: 6 } }}>
      <TagsContext.Provider value={new Map()}>
        <StarContext.Provider value={() => Promise.resolve(true)}>
          <PlayerList
            players={players}
            canPick
            action="Draft"
            teams={12}
            onPick={() => undefined}
            columns={columns}
          />
        </StarContext.Provider>
      </TagsContext.Provider>
    </ByesContext.Provider>,
  );
}

const rows = () => screen.getAllByRole("listitem");

describe("the columns of a wide list", () => {
  it("say the bye, the chance at the named pick and a star, with a dash for no chance", () => {
    const { container } = list({ season: "2026", chances, stale: false });
    expect(container.querySelector(".otp-head-row")?.textContent).toBe("PlayerByeThere at 9.02");
    expect(rows()[0]!.textContent).toContain("Bye week: 6");
    expect(rows()[0]!.textContent).toContain("There at 9.02: 62%");
    expect(rows()[1]!.textContent).toContain("Bye week: unknown");
    expect(rows()[1]!.textContent).toContain("There at 9.02: unknown");
    expect(container.querySelectorAll(".otc-star")).toHaveLength(2);
    expect(rows()[0]!.querySelector(".otp-there")?.hasAttribute("data-stale")).toBe(false);
  });

  it("dim the figures of an earlier board", () => {
    list({ season: "2026", chances, stale: true });
    expect(rows()[0]!.querySelector(".otp-there")?.hasAttribute("data-stale")).toBe(true);
  });

  it("have no chance in an auction or with the advice hidden", () => {
    const { container } = list({ season: "2026", chances: null, stale: false });
    expect(container.textContent).not.toContain("There at");
    expect(rows()[0]!.textContent).toContain("Bye week: 6");
  });

  it("are left out of the list picked by hand", () => {
    const { container } = list(undefined);
    expect(container.querySelector(".otp-head-row, .otp-bye, .otp-there, .otc-star")).toBeNull();
  });
});
