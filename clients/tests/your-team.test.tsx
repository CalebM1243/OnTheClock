/** The advice tab after the person's last pick: their team, not an empty page. */
import { cleanup, render, screen, within } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { DraftSnapshot } from "../src/core/api.gen";
import type { DraftState } from "../src/core/state";
import { buildView } from "../src/core/view";
import { picksToGo } from "../src/core/your-team";
import { Panel } from "../src/ui/Panel";
import { NOW, auctionState, demoState } from "./helpers";

afterEach(cleanup);

const SLOT = 7;
const ME = `m${SLOT}`;

interface Own {
  /** The person's next pick; null for none left. */
  readonly next?: number | null;
  /** Roster spots still open. */
  readonly open?: number;
  /** Picks the draft still has to make. */
  readonly toGo?: number;
  readonly status?: DraftSnapshot["status"];
}

/** The demo draft with the person's picks and spots as given. */
function at(own: Own = {}, from: DraftState = demoState({ picksMade: 150, slot: SLOT })) {
  const live = structuredClone(from.live!) as any;
  const snapshot = live.snapshot;
  const total = snapshot.context.settings.teams * snapshot.context.settings.rounds;
  const toGo = own.toGo ?? 11;
  snapshot.picksMade = total - toGo;
  snapshot.picksLeft = toGo;
  snapshot.status = own.status ?? "drafting";
  if (toGo === 0) snapshot.onTheClock = null;
  const next = own.next === undefined ? null : own.next;
  for (const turn of snapshot.turns) {
    if (turn.managerId === ME) Object.assign(turn, { nextPickNo: next, picksBefore: null });
  }
  for (const team of snapshot.teams) {
    if (team.managerId === ME) team.rosterSpotsLeft = own.open ?? 0;
    else if (toGo === 0) team.rosterSpotsLeft = 0;
  }
  return { ...from, live } as DraftState;
}

const view = (state: DraftState, slot: number | null = SLOT) => buildView(state, slot, NOW);

describe("after the person's last pick", () => {
  it("shows the team and says when the grade comes", () => {
    const shown = view(at({ toGo: 11 }));
    expect(shown.yourTeam).toEqual({
      line: "Your grade comes when the last pick is in. 11 picks to go.",
    });
    expect(shown.advice).toMatchObject({ reason: "", notes: [], fresh: true });
    expect(view(at({ toGo: 1 })).yourTeam?.line).toContain(" 1 pick to go.");
  });

  it("says the draft is complete while the report is on its way", () => {
    for (const status of ["drafting", "complete"] as const) {
      const shown = view(at({ toGo: 0, status }));
      expect(shown.clock).toMatchObject({ mode: "complete", headline: "Draft complete" });
      expect(shown.clock?.sub).toBe("Working out your grade…");
      expect(shown.yourTeam).toEqual({ line: null });
    }
  });

  it("goes back to advice when a pick is undone", () => {
    const board = demoState({ picksMade: 30, slot: SLOT });
    expect(view(at({ toGo: 150, open: 0 }, board)).advice.best).toBeNull();
    const undone = view(at({ toGo: 150, open: 1, next: 31 }, board));
    expect(undone.yourTeam).toBeNull();
    expect(undone.advice).toEqual(view(board).advice);
    expect(undone.advice.best).not.toBeNull();
  });

  it("stays as it was with a traded pick still to make on a full roster", () => {
    expect(view(at({ open: 0, next: 160 })).yourTeam).toBeNull();
  });

  it("says so when spots are open and no pick is left", () => {
    const shown = view(at({ open: 2 }));
    expect(shown.yourTeam).toBeNull();
    expect(shown.advice.reason).toBe(
      "You have no picks left. 2 spots are open: fill them from free agents after the draft.",
    );
    expect(view(at({ open: 1 })).advice.reason).toContain("1 spot is open: fill it from");
  });

  it("says nothing of open spots in a draft too short to fill a team", () => {
    // A rookie draft: four rounds, and the rest of the team is already there.
    const state = at({ open: 21 });
    (state.live!.snapshot.context.settings as any).rounds = 4;
    expect(view(state).advice.reason).toBe("You have no picks left in this draft.");
  });

  it("counts the picks to go as the server does, without keepers still to show", () => {
    const state = at({ toGo: 11 });
    (state.live!.snapshot as any).picksLeft = 9;
    expect(view(state).yourTeam?.line).toContain(" 9 picks to go.");
    (state.live!.snapshot as any).picksLeft = null;
    expect(picksToGo(state.live!.snapshot)).toBe(11);
  });

  it("leaves someone who only watches as before", () => {
    const state = at({ toGo: 0 });
    const shown = view(state, null);
    expect(shown.yourTeam).toBeNull();
    expect(shown.clock?.headline).toBe("Draft in progress");
  });

  it("does not show before the draft, or with rounds unknown count picks", () => {
    expect(view(at({ status: "pre_draft" })).yourTeam).toBeNull();
    const snapshot = structuredClone(at().live!.snapshot) as any;
    snapshot.context.settings.rounds = 0;
    expect(picksToGo(snapshot)).toBeNull();
  });
});

describe("after the person's last purchase in an auction", () => {
  const auction = (open: number) => at({ open }, auctionState());

  it("shows the team and waits for the last sale", () => {
    expect(view(auction(0)).yourTeam).toEqual({
      line: "You finished with $140 unspent. Your grade comes when the last player is sold.",
    });
    const broke = structuredClone(auction(0)) as any;
    for (const team of broke.live.snapshot.teams) team.budgetLeft = 0;
    expect(view(broke).yourTeam?.line).toMatch(/^You spent all your money\. Your grade/);
    expect(view(auction(3)).yourTeam).toBeNull();
  });
});

describe("the panel", () => {
  const draw = (state: DraftState) =>
    render(<Panel view={view(state)} onChooseSlot={vi.fn()} onRetry={vi.fn()} />);

  it("lists the team with NFL teams, once", () => {
    const state = at();
    draw(state);
    const page = screen.getByRole("region", { name: "That's your team" });
    const first = state.live!.snapshot.teams.find((team) => team.managerId === ME)!.entries[0]!;
    expect(within(page).getByText(first.player.name, { exact: false })).toBeTruthy();
    expect(page.querySelector(".otc-sheet-club")?.textContent).toMatch(/(QB|RB|WR|TE) [A-Z]{2,3}/);
    expect(document.querySelector(".otc-foot")).toBeNull();
    expect(document.querySelector(".otc-rail")).toBeNull();
    expect(document.querySelector(".otc-updating")).toBeNull();
  });
});
