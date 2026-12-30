/**
 * A finished league asks for nothing until summer (#3175): its new settings, draft order and
 * date aren't there before, so "not read yet" and a list of things to do would be asked of
 * nobody. Whether it is over is what this browser was last told (league/over-leagues.ts): an
 * ESPN league's next season, or a Sleeper league's new id, isn't.
 */
import type { TextStore } from "../dashboard/remembered";
import { leagueOver } from "../league/over-leagues";
import type { LeagueSetup } from "./league-setup";

export const OPENS_IN_SUMMER = "Your league's new season opens in summer.";

const JUNE = 5;
const DECEMBER = 11;

export function waitsForSummer(
  { source }: Pick<LeagueSetup, "source">,
  storage: TextStore,
  now = Date.now(),
): boolean {
  const month = new Date(now).getMonth();
  if (source.kind === "typed" || (month >= JUNE && month < DECEMBER)) return false;
  return leagueOver({ storage, platform: source.kind }, source.id);
}
