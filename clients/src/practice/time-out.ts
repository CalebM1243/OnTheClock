/** Whom a person gets when their time runs out: the first player left on their own list,
 * else the next by usual pick who fits the team. Never the panel's advice: missing a turn
 * must not be the best way to draft. */
import type { DraftSnapshot, Position, TeamState } from "../core/api.gen";
import { LIST_TAGS, listTag } from "../core/my-list";
import { openStarterFor } from "../core/my-team";
import { tagOf, type PlayerTag } from "../core/tags";
import {
  makePick,
  playersLeft,
  practiceState,
  type Answer,
  type Client,
  type PracticePlayer,
  type PracticeState,
} from "./load";

/** Enough of the players left to hold everyone's list and every position. */
const LOOK_AT = 300;
/** Positions a bench has no use for a second of. */
const ONE_IS_ENOUGH: readonly string[] = ["QB", "K", "DEF"];

/** The person's own list among the players left, in its own order. */
function firstListed(
  left: readonly PracticePlayer[],
  tags: ReadonlyMap<string, PlayerTag>,
): PracticePlayer | undefined {
  const rank = (p: PracticePlayer): number => {
    const tag = tagOf(tags, p.playerId);
    const kind = tag?.tag ? LIST_TAGS.indexOf(tag.tag) : 0;
    return tag?.place ?? 1_000 + kind;
  };
  return left
    .filter((p) => listTag(tags, p.playerId) !== null)
    .sort((a, b) => rank(a) - rank(b))
    .at(0);
}

function fits(player: PracticePlayer, team: TeamState): boolean {
  const { position } = player;
  if (position === null) return false;
  if (openStarterFor(team.openSlots, position as Position) !== null) return true;
  // Every pick left is needed for the lineup.
  if (team.openStarters >= team.rosterSpotsLeft) return false;
  return (
    !ONE_IS_ENOUGH.includes(position) || (team.positionCounts[position as Position] ?? 0) === 0
  );
}

export function whoAtTimeOut(
  left: readonly PracticePlayer[],
  tags: ReadonlyMap<string, PlayerTag>,
  team: TeamState | null,
): PracticePlayer | null {
  const own = firstListed(left, tags);
  if (own !== undefined) return own;
  return (team === null ? undefined : left.find((p) => fits(p, team))) ?? left[0] ?? null;
}

/** The person's own pick in a snake draft. When that turn was over already (the clock and a
 * tap at the same moment, or two tabs), it is dropped and the draft shown as it stands. */
export async function pickOnce(
  api: Client,
  draft: PracticeState,
  playerId: string,
): Promise<Answer<PracticeState>> {
  const answer = await makePick(api, draft.draftId, playerId, draft.clock?.pickNo);
  if (answer.ok || answer.status !== 409) return answer;
  const now = await practiceState(api, draft.draftId);
  return now.ok && now.value.picksMade > draft.picksMade ? now : answer;
}

export async function pickAtTimeOut(
  api: Client,
  draft: PracticeState,
  snapshot: DraftSnapshot | null,
  tags: ReadonlyMap<string, PlayerTag>,
): Promise<Answer<PracticeState>> {
  const left = await playersLeft(api, draft.draftId, "", null, LOOK_AT);
  if (!left.ok) return left;
  const team = snapshot?.teams.find((t) => t.managerId === draft.managerId) ?? null;
  const who = whoAtTimeOut(left.value, tags, team);
  if (who === null) return { ok: false, status: 0, message: "There is no player left to take." };
  return pickOnce(api, draft, who.playerId);
}
