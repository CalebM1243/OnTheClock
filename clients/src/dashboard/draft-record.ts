/** Makes the record of a finished draft from its live report; draft-record-store.ts keeps it. */
import type { DraftContext } from "../core/api.gen";
import { ESPN_FEED_ID } from "../core/ids";
import { reportView } from "../core/report-view";
import { rookieDraft } from "../core/rookie";
import type { DraftState } from "../core/state";
import type { DraftRecord } from "./draft-record-store";

function pickedAt(
  entry: { readonly pickNo: number | null; readonly auctionAmount: number | null },
  teams: number,
): string {
  if (entry.auctionAmount !== null) return `$${entry.auctionAmount}`;
  if (entry.pickNo === null) return "Kept";
  const round = Math.ceil(entry.pickNo / teams);
  return `${round}.${String(entry.pickNo - (round - 1) * teams).padStart(2, "0")}`;
}

type Graded = Pick<DraftRecord, "grade" | "tone" | "place" | "teams" | "notes" | "left"> & {
  /** The manager whose team it is. */
  readonly key: string | undefined;
};

/** What the report says of the team; for a rookie draft, which has none, an empty grade
 * once every pick is in. Null while there is nothing to keep. */
function gradeOf(state: DraftState, context: DraftContext, slot: number | null): Graded | null {
  if (rookieDraft(context)) {
    if (state.live?.snapshot.status !== "complete") return null;
    const key = context.slotToManagerId[String(slot)];
    return { key, grade: "", tone: "a", place: 1, teams: context.settings.teams, notes: [] };
  }
  if (state.draftReport?.report.draftId !== context.draftId) return null;
  const view = reportView(state, slot);
  const mine = view?.mine;
  if (!view || !mine) return null;
  return {
    key: mine.key,
    grade: mine.grade,
    tone: mine.gradeTone,
    place: mine.rank,
    teams: view.rows.length,
    notes: view.notes.map((note) => note.slice(0, 400)),
    left: view.left.slice(0, 10),
  };
}

/** The record of the team in column `slot`, once the followed draft's report is in; null
 * before that, without a team, or for a draft of no league (a mock or practice draft). */
export function draftRecordOf(
  state: DraftState,
  following: { readonly draftId: string; readonly slot: number | null; readonly who: string },
): DraftRecord | null {
  const context = state.live?.snapshot.context;
  if (!context?.leagueId) return null;
  const graded = gradeOf(state, context, following.slot);
  if (graded === null) return null;
  const team = state.live?.snapshot.teams.find((t) => t.managerId === graded.key);
  if (team === undefined || team.entries.length === 0) return null;
  const platform = ESPN_FEED_ID.test(following.draftId) ? "espn" : "sleeper";
  const picks = [...team.entries]
    .sort((a, b) => (a.pickNo ?? Infinity) - (b.pickNo ?? Infinity))
    .map((entry) => ({
      at: pickedAt(entry, context.settings.teams),
      id: entry.player.playerKey.slice(0, 40),
      name: entry.player.name.slice(0, 60),
      pos: entry.player.position,
      team: entry.player.nflTeam,
    }));
  return {
    league: `${platform}:${context.leagueId}`,
    season: context.season,
    who: following.who,
    draftId: following.draftId,
    grade: graded.grade,
    tone: graded.tone,
    place: graded.place,
    teams: graded.teams,
    notes: graded.notes,
    picks,
    ...(graded.left?.length ? { left: graded.left } : {}),
  };
}
