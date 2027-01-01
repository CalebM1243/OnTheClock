/** What the Monday mock page says, worked out from the server's answer. Pure. */
import type {
  ChangedPick,
  Changes,
  DraftPick,
  MondayDraftOut,
  MondayOut,
  MondayPick,
  Moved,
} from "../core/api.gen";
import { roundPick } from "../core/round-pick";
import type { LeagueSetup } from "../site/league-setup";

/** Why there is no Monday mock for a league, or "". */
export function notFor(setup: LeagueSetup, dynasty: boolean): string {
  const { kind } = setup.source;
  if (kind === "typed") return "Choose your league above to have it drafted every Monday.";
  if (kind === "yahoo") return "The Monday mock is for ESPN and Sleeper leagues, not Yahoo.";
  if (setup.auction) return "The Monday mock is for snake drafts, and yours is an auction.";
  if (setup.formatName === "guillotine") return "There is no Monday mock for guillotine leagues.";
  if (dynasty || setup.formatName === "dynasty") {
    return "The Monday mock is for redraft leagues, not dynasty ones.";
  }
  return "";
}

/** "Mar 8" for the server's "2027-03-08". */
export const dayOf = (week: string): string =>
  new Date(`${week}T00:00:00Z`).toLocaleDateString("en-US", {
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });

export const teamsIn = (draft: MondayDraftOut): number => draft.seats.length;

/** The draft spot each pick belongs to. The picks say who made them, so a round's way (up or
 * back) is the one that fits more of its picks; a traded pick is the odd one out. */
export function spots(draft: MondayDraftOut): ReadonlyMap<number, number> {
  const teams = teamsIn(draft);
  const slot = new Map(draft.seats.map((s) => [s.team, s.slot]));
  const out = new Map<number, number>();
  for (let round = 1; round <= draft.rounds; round += 1) {
    const picks = draft.picks.filter((p) => p.round === round);
    const ahead = (p: MondayPick): number => ((p.pickNo - 1) % teams) + 1;
    const back = (p: MondayPick): number => teams + 1 - ahead(p);
    const fits = (way: (p: MondayPick) => number): number =>
      picks.filter((p) => slot.get(p.team) === way(p)).length;
    const way = fits(back) > fits(ahead) ? back : ahead;
    for (const p of picks) out.set(p.pickNo, way(p));
  }
  return out;
}

/** The draft as the draft board draws it. */
export function boardPicks(draft: MondayDraftOut): readonly DraftPick[] {
  const teams = teamsIn(draft);
  const seats = new Map(draft.seats.map((s) => [s.team, s]));
  const spot = spots(draft);
  return draft.picks.map((p) => {
    const seat = seats.get(p.team);
    return {
      accountRecorded: null,
      auctionAmount: null,
      draftId: "monday",
      draftSlot: spot.get(p.pickNo) ?? 1,
      isKeeper: p.kept,
      manager: {
        displayName: null,
        division: null,
        draftSlot: seat?.slot ?? null,
        hasAccount: null,
        platformId: p.team,
        teamName: seat?.name ?? null,
        userId: null,
      },
      observedAt: draft.playedAt,
      pickNo: p.pickNo,
      pickedAt: null,
      pickedByUserId: null,
      platform: "sleeper",
      player: {
        name: p.name,
        nflTeam: p.nflTeam,
        platformId: p.playerId,
        playerKey: `sleeper:${p.playerId}`,
        position: p.position as DraftPick["player"]["position"],
      },
      round: p.round,
      roundPick: ((p.pickNo - 1) % teams) + 1,
    };
  });
}

/** The name to say for a team: yours is "You". */
export function nameOf(draft: MondayDraftOut, team: string | null): string {
  if (team === draft.me) return "You";
  return draft.seats.find((s) => s.team === team)?.name ?? "Another team";
}

export interface TeamRow {
  readonly pick: MondayPick;
  readonly changed: ChangedPick | null;
}

/** One team's picks in order; your own with what they were a week before. */
export function teamRows(
  draft: MondayDraftOut,
  team: string,
  changes: Changes | null,
): readonly TeamRow[] {
  const yours = team === draft.me ? (changes?.yours ?? []) : [];
  return draft.picks
    .filter((p) => p.team === team)
    .map((pick) => ({ pick, changed: yours.find((c) => c.now.pickNo === pick.pickNo) ?? null }));
}

/** "from pick 31 to 19", or what else can be said of his picks. */
export function movedWords(moved: Moved): string {
  const { wasPick, nowPick } = moved;
  if (wasPick === null && nowPick === null) return "Not drafted in either";
  if (wasPick === null) return `Not drafted before, now pick ${nowPick}`;
  if (nowPick === null) return `Was pick ${wasPick}, now not drafted`;
  return wasPick === nowPick ? `Still pick ${nowPick}` : `Went from pick ${wasPick} to ${nowPick}`;
}

/** Whether he goes sooner (up), later (down) or the same. */
export function wayOf({ wasPick, nowPick }: Moved): "up" | "down" | null {
  const was = wasPick ?? Infinity;
  const now = nowPick ?? Infinity;
  return was === now ? null : now < was ? "up" : "down";
}

/** Who has him now, and who had him. */
export function whoWords(draft: MondayDraftOut, moved: Moved): string {
  const { wasTeam, nowTeam } = moved;
  if (nowTeam === null) return wasTeam === null ? "" : `${nameOf(draft, wasTeam)} had him`;
  const now = nowTeam === draft.me ? "You get him" : `To ${nameOf(draft, nowTeam)}`;
  if (wasTeam === null) return now;
  return wasTeam === nowTeam ? `${now} again` : `${now}, was ${lower(nameOf(draft, wasTeam))}`;
}

const lower = (name: string): string => (name === "You" ? "yours" : name);

/** The move behind a changed pick, unless it is one of the two players' own. */
export function becauseWords({ because, now, was }: ChangedPick): string {
  if (because === null) return "";
  if (because.playerId === was.playerId && because.nowPick !== null) {
    return because.nowPick < now.pickNo
      ? `${was.name} is gone by then, at pick ${because.nowPick}`
      : `${was.name} now goes later, at pick ${because.nowPick}`;
  }
  if (because.playerId === was.playerId) return `${was.name} now goes undrafted`;
  if (because.playerId === now.playerId) return `${now.name} moved on the list`;
  return `After ${because.name} ${movedWords(because).toLowerCase()}`;
}

/** The first line of the page: what a week did to your team. */
export function headline(got: MondayOut): string {
  const { changes } = got;
  if (changes === null) {
    return got.weeks.length > 1
      ? "Nothing to compare this one with."
      : "Your first Monday mock. Next Monday you'll see what changed.";
  }
  const since = dayOf(changes.since);
  const n = changes.yours.length;
  if (n > 0) return `${n} of your picks changed since ${since}.`;
  return changes.moved.length === 0
    ? `Nothing changed since ${since}. The same list gives the same draft.`
    : `Your team is the same as on ${since}.`;
}

/** Where the draft order is from, or "" once the league has set it. */
export function orderWords(draft: MondayDraftOut): string {
  if (draft.order === "set") return "";
  const from = {
    last: "this uses last season's",
    chosen: "you draft from the spot you chose",
    random: "we drew one",
  }[draft.order];
  return `Your league hasn't set its draft order, so ${from}.`;
}

/** The season whose points the advice went by, while this year's are not out. */
export const pointsWords = (draft: MondayDraftOut): string =>
  draft.pointsSeason === null
    ? ""
    : `The new season's projections aren't out yet, so your picks go by ${draft.pointsSeason} points.`;

export const atPick = (pick: MondayPick, teams: number): string => roundPick(pick.pickNo, teams);

/** When the next one is played, as a day of the reader's own clock. */
export const nextWords = (at: string | null, timeZone?: string): string =>
  at === null
    ? ""
    : `The next one is on ${new Date(at).toLocaleDateString("en-US", {
        weekday: "long",
        month: "short",
        day: "numeric",
        ...(timeZone === undefined ? {} : { timeZone }),
      })}.`;

/** The players the "week by week" list offers: your own first, then the rest by pick. */
export function choices(draft: MondayDraftOut): readonly [string, readonly MondayPick[]][] {
  const mine = draft.picks.filter((p) => p.team === draft.me);
  return [
    ["Your team", mine],
    ["Everyone else", draft.picks.filter((p) => p.team !== draft.me)],
  ];
}
