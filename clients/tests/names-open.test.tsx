/** Names that opened nothing until 29 December 2026 and now open the player's view. */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import type { ComponentChildren } from "preact";
import { afterEach, expect, it, vi } from "vitest";

import type {
  AdviceManOut,
  CardSideOut,
  LineupHoleOut,
  LineupPlayerOut,
  NflGameOut,
  PickupGradedOut,
  TransactionCard,
} from "../src/core/api.gen";
import type { MyLeague } from "../src/league/all-leagues";
import { FixRow } from "../src/league/fix-row";
import { Recap } from "../src/league/Recap";
import { PlayerOpener, type TapPlayer } from "../src/player/Tap";
import { Pickups } from "../src/record/Pickups";
import { Game } from "../src/sundayplan/GameCard";
import { gameRows, men } from "../src/sundayplan/model";
import { Moves } from "../src/yearbook/parts";

vi.mock("../src/player/PlayerSheet", () => ({
  PlayerSheet: ({ player }: { player: TapPlayer }) => (
    <dialog open data-testid="view">
      {[player.playerId, player.at?.platform, player.at?.leagueId].filter(Boolean).join(" ")}
    </dialog>
  ),
}));

afterEach(cleanup);

const man = (playerId: string, name: string): AdviceManOut => ({
  playerId,
  name,
  position: "RB",
  team: "BUF",
});
const MADE_UP = man("71", "Jarek Harlow");
const OTHER = man("72", "Milo Trent");

const show = (children: ComponentChildren) =>
  render(<PlayerOpener platform="sleeper">{children}</PlayerOpener>);

/** Presses what is drawn for him and reads whom the view asked for. */
async function opens(playerId: string, said = playerId): Promise<void> {
  const button = document.querySelector<HTMLElement>(`[data-player="${playerId}"]`);
  expect(button).not.toBeNull();
  fireEvent.click(button as HTMLElement);
  await waitFor(() => expect(screen.getByTestId("view").textContent).toBe(said));
}

const side: CardSideOut = {
  team: 1,
  gain: 12,
  gets: [MADE_UP.name],
  getsPlayers: [MADE_UP],
  gives: [OTHER.name],
  givesPlayers: [OTHER],
  firstWeek: 5,
  trail: [],
  trailWeeks: [],
  weeks: 4,
};
const CARD = {
  moves: [
    {
      kind: "trade",
      week: 4,
      winner: 1,
      swing: 12,
      sides: [side, { ...side, team: 2, gain: -12 }],
    },
  ],
  teams: [],
  teamNames: {},
  luck: null,
  regret: null,
} as unknown as TransactionCard;

it("both players of a trade in the season recap", async () => {
  show(<Recap input={{ transactions: CARD }} />);
  await opens("71");
  await opens("72");
});

it("the draft steal in the season recap", async () => {
  const draft = [{ team: "Team 1", player: "Jarek Harlow", man: MADE_UP, round: 9, surplus: 40 }];
  show(<Recap input={{ draft }} />);
  await opens("71");
});

it("the best trades in the Yearbook", async () => {
  show(<Moves card={CARD} />);
  await opens("71");
});

it("an advised pickup in the lineup record", async () => {
  const row: PickupGradedOut = {
    week: 3,
    add: MADE_UP,
    drop: OTHER,
    by: "you",
    lost: false,
    points: 4,
    weeks: 2,
  };
  const total = { advised: 1, made: 1, scored: 1, madePoints: 4, allPoints: 4, lost: 0 };
  const body = { pickups: [row], season: 2027, scored: true, total };
  const fetch = () => Promise.resolve({ status: 200, json: () => Promise.resolve(body) });
  show(<Pickups serverUrl="" fetch={fetch} token="" platform="sleeper" leagueId="1" />);
  await screen.findByText(/Week 3: add/);
  await opens("71");
  await opens("72");
});

it("the name of the man who won't score, beside his picture", async () => {
  const hole = { slot: "RB", player: MADE_UP, reason: "bye", fix: null };
  show(<FixRow hole={hole as unknown as LineupHoleOut} goal="win" words="" />);
  fireEvent.click(document.querySelector(".ot-tapname") as HTMLElement);
  await waitFor(() => expect(screen.getByTestId("view").textContent).toBe("71"));
});

it("a starter on Your Sunday, asked about in the league he starts in", async () => {
  const league = { platform: "espn", leagueId: "55", name: "Made-up", username: null };
  const starter = { ...MADE_UP, team: "BUF", projected: 9 } as unknown as LineupPlayerOut;
  const game = { home: "BUF", away: "KC", state: "ahead", kickoff: null } as unknown as NflGameOut;
  const week = { league: league as unknown as MyLeague, starts: [starter], against: [], empty: [] };
  const [row] = gameRows([game], men([week]));
  show(<Game row={row!} top={false} fresh={false} turn={undefined} many={false} most={9} />);
  await opens("71", "71 espn 55");
});
