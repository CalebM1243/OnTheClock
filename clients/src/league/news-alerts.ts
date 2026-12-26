/**
 * News alerts on the League page: what the server reports (an injured roster player and
 * what his status costs in rest-of-season points, or a free player rising fast), plus
 * what changed since this browser last looked. The server keeps nothing per person, so
 * "new" is decided here, from the statuses this browser saw last time (kept in its own
 * storage key, per league, and only player ids with a status).
 */
import type { WaiverAdvice, WaiverAlert, WaiverMove, WaiverPlayer } from "../core/api.gen";
import { plural } from "./plural";
import { nextWeeks } from "./weeks";

/** Player id -> his status as last seen: an injury designation, or `rising`. */
export type Seen = Readonly<Record<string, string>>;

const SEEN_KEY = "ontheclock.league.alerts.v1";
/** Leagues kept: the oldest seen are forgotten past this. */
export const LEAGUES_KEPT = 10;
const ID = /^[A-Za-z0-9_:.-]{1,80}$/;
const STATUS = /^[A-Za-z /-]{1,30}$/;

interface Stored {
  readonly leagues: Readonly<Record<string, { readonly at: number; readonly seen: Seen }>>;
}

type Store = { getItem(key: string): string | null; setItem(key: string, value: string): void };

function read(store: Pick<Store, "getItem">): Stored {
  let raw: unknown;
  try {
    raw = JSON.parse(store.getItem(SEEN_KEY) ?? "null");
  } catch {
    return { leagues: {} };
  }
  const leagues = (raw as { leagues?: unknown } | null)?.leagues;
  if (typeof leagues !== "object" || leagues === null) return { leagues: {} };
  const out: Record<string, { at: number; seen: Seen }> = {};
  for (const [key, value] of Object.entries(leagues)) {
    const entry = value as { at?: unknown; seen?: unknown } | null;
    if (!ID.test(key) || typeof entry?.at !== "number") continue;
    const seen = readSeen(entry.seen);
    if (seen !== null) out[key] = { at: entry.at, seen };
  }
  return { leagues: out };
}

function readSeen(value: unknown): Seen | null {
  if (typeof value !== "object" || value === null) return null;
  const seen: Record<string, string> = {};
  for (const [pid, status] of Object.entries(value)) {
    if (ID.test(pid) && typeof status === "string" && STATUS.test(status)) seen[pid] = status;
  }
  return seen;
}

/** What this browser saw for a league last time (`null`: never looked here). */
export function loadSeen(store: Pick<Store, "getItem">, league: string): Seen | null {
  return read(store).leagues[league]?.seen ?? null;
}

/** Keep what is shown now, as the next visit's baseline. Never throws. */
export function saveSeen(store: Store, league: string, seen: Seen, now: number): void {
  if (!ID.test(league)) return;
  const leagues = { ...read(store).leagues, [league]: { at: now, seen } };
  const kept = Object.entries(leagues)
    .sort((a, b) => b[1].at - a[1].at)
    .slice(0, LEAGUES_KEPT);
  try {
    store.setItem(SEEN_KEY, JSON.stringify({ leagues: Object.fromEntries(kept) }));
  } catch {
    // Storage full or off: alerts still show, only "new" can't be told next time.
  }
}

/** The statuses behind an answer: injured roster players and rising free players. */
export function statusesOf(advice: WaiverAdvice): Seen {
  const seen: Record<string, string> = {};
  for (const p of advice.roster) if (p.injury !== null) seen[p.playerId] = p.injury;
  for (const a of advice.alerts) {
    seen[a.player.playerId] = a.kind === "rising" ? "rising" : (a.player.injury ?? "");
  }
  return seen;
}

/** Whether an alert is news since `before` (everything is, on a first visit: no). */
export function isNew(alert: WaiverAlert, before: Seen | null): boolean {
  if (before === null) return false;
  const now = alert.kind === "rising" ? "rising" : (alert.player.injury ?? "");
  return before[alert.player.playerId] !== now;
}

/** Roster players whose status cleared since `before`: back to a full week. */
export function cleared(advice: WaiverAdvice, before: Seen | null): readonly WaiverPlayer[] {
  if (before === null) return [];
  return advice.roster.filter(
    (p) => p.injury === null && before[p.playerId] !== undefined && before[p.playerId] !== "rising",
  );
}

/** Whether an alert asks for something the moves below don't cover: a starter who can't
 * play, one in doubt to look at before kickoff, a rising player where no move adds
 * anyone at his position, or a pickup the page doesn't list. The rest (a man on the bench who is hurt) waits below. */
export function asks(alert: WaiverAlert, moves: readonly WaiverMove[]): boolean {
  const listed = (id: string): boolean => moves.some((move) => move.add.playerId === id);
  if (alert.kind === "rising") {
    return !moves.some((move) => move.add.position === alert.player.position);
  }
  if (alert.action === "played") return false;
  if (alert.action === "watch") {
    if (alert.inSetLineup === true && !alert.inLineup) return true;
    return alert.inLineup && !alert.inactivesOut;
  }
  if (alert.inSetLineup ?? alert.inLineup) return true;
  return alert.replacement !== null && !listed(alert.replacement.add.playerId);
}

/** Rising players that may stand over the moves: more would bury the advice. */
const RISING_ABOVE = 2;

/** Which alerts stand over the moves and which fold under them; each is in one of the two.
 * An injured player who is news leads. A rising player leads only where `asks` says so,
 * new or not, and only the two worth the most. */
export function sortAlerts(
  alerts: readonly WaiverAlert[],
  moves: readonly WaiverMove[],
  before: Seen | null,
): { readonly above: readonly WaiverAlert[]; readonly below: readonly WaiverAlert[] } {
  const rising = alerts
    .filter((alert) => alert.kind === "rising" && asks(alert, moves))
    .sort((a, b) => b.pointsAtStake - a.pointsAtStake)
    .slice(0, RISING_ABOVE);
  const injured = alerts.filter(
    (alert) => alert.kind !== "rising" && (isNew(alert, before) || asks(alert, moves)),
  );
  const above = [...injured, ...rising];
  return { above, below: alerts.filter((alert) => !above.includes(alert)) };
}

/** The closed line over the alerts under the moves: what is in it. */
export function restLabel(alerts: readonly WaiverAlert[]): string {
  const injured = alerts.filter((alert) => alert.kind !== "rising");
  const rising = alerts.length - injured.length;
  const benched = injured.every((alert) => alert.inSetLineup === false);
  const onBench = benched ? " on your bench" : "";
  if (rising === 0) return plural(injured.length, "injured player") + onBench;
  const lead = plural(rising, "rising player");
  return injured.length === 0 ? lead : `${lead}, ${injured.length} injured${onBench}`;
}

/** A rising player under the moves: why he is listed, without asking for a claim. */
export function foldedRisingText(alert: WaiverAlert): string {
  const adds = alert.adds === null ? "" : ` (${alert.adds.toLocaleString("en-US")} adds today)`;
  const limit = limitText(alert.overLimit, alert.player);
  return `Rising fast${adds}.${limit && ` ${limit}`}`;
}

/** A rising player who adds under 0.1 points over several weeks (his claim comes from the
 * next few weeks' estimate, which weighs near weeks most). */
function noHelpOver(alert: WaiverAlert): string {
  return `Under 0.1 pts, ${nextWeeks(alert.weeks)}`;
}

/** What an alert is worth, for the right of its row. */
export interface Stake {
  /** "−12.4 pts", or null where it moves nothing. */
  readonly points: string | null;
  /** The weeks it counts ("next 6 weeks"), or in words that nothing moves. */
  readonly span: string;
}

export function stakeOf(alert: WaiverAlert): Stake {
  const rising = alert.kind === "rising";
  if (alert.pointsAtStake >= 0.05) {
    return {
      points: `${rising ? "+" : "−"}${alert.pointsAtStake.toFixed(1)} pts`,
      span: nextWeeks(alert.weeks),
    };
  }
  if (rising) {
    return { points: null, span: alert.weeks <= 1 ? "No help this week" : noHelpOver(alert) };
  }
  return {
    points: null,
    span: alert.inSetLineup === true ? "In your lineup" : "No effect on your lineup",
  };
}

/** The note on a suggestion that would take the team over a league position limit;
 * empty otherwise (and from a server that doesn't send limits). */
export function limitText(limit: number | null | undefined, player: WaiverPlayer): string {
  return typeof limit === "number"
    ? `Your league allows ${limit} at ${player.position ?? "that position"}. Check that this fits.`
    : "";
}

const BEFORE_KICKOFF = "Check the inactives about 90 minutes before his kickoff";

/** `inLineup` is "he'd start if healthy": a player in doubt can still be left out.
 * `inSet` is whether he is in the lineup the person set (`undefined`: a server from before
 * it was sent, worded as it always was; `null`: not known). */
function watchText(
  inLineup: boolean,
  benched: boolean,
  inSet: boolean | null | undefined,
  inactivesOut: boolean | undefined,
): string {
  if (!inLineup) {
    if (inSet === true) return "He's in your lineup. See the Lineup tab.";
    if (inSet === null) return "See the Lineup tab.";
    return ""; // "No effect on your lineup" already stands on the right
  }
  // The inactive list is out and he is still projected to play: nothing left to check.
  if (inactivesOut === true) {
    return benched
      ? "The inactives are out and he is still projected to play."
      : "He still starts. The inactives are out and he is still projected to play.";
  }
  return benched
    ? `He is left out of your best lineup while in doubt. ${BEFORE_KICKOFF}: if he is cleared, he may be worth starting.`
    : `He still starts for now. ${BEFORE_KICKOFF}.`;
}

/** The weeks a fix's points count, inside a sentence. */
function gainWeeks(move: WaiverMove): string {
  const weeks = move.weeks ?? move.weeksLeft;
  if (typeof weeks !== "number") return "over the next weeks";
  return weeks <= 1 ? nextWeeks(weeks) : `over the ${nextWeeks(weeks)}`;
}

/** Why a fix only counts from next week: a claim runs later; anyone else has played. */
function nextWeek(move: WaiverMove): string {
  if (!move.fromNextWeek) return "";
  if (move.addable === "claim" || move.addable === "no") return ", from next week";
  const why =
    move.add.projected === 0
      ? `nothing expected from ${move.add.name} this week`
      : `${move.add.name}'s game has started`;
  return `, from next week (${why})`;
}

/** The first sentence for a player who is ruled out: it follows where he sits in the
 * lineup the person set (`undefined`: a server from before it was sent; `null`: not known).
 * With no word on that he is told to look only if he'd start healthy, else kept on the bench. */
function sitFirst(alert: WaiverAlert): string {
  if (alert.bestBall === true) return "He can't score this week.";
  if (alert.inSetLineup === true) return "In your lineup and out this week.";
  if (alert.inSetLineup === false) return "He's already on your bench.";
  return alert.inLineup ? "He's out this week. Check your lineup." : "Keep him on the bench.";
}

/** Whether he is in the lineup the person set and can't play: his row leads to Lineup. */
export const mustSit = (alert: WaiverAlert): boolean =>
  (alert.action === "sit" || alert.action === "replace") &&
  alert.inSetLineup === true &&
  alert.bestBall !== true;

/** What follows it: a pickup at his position, or that there is none; "" where the page's
 * moves say the rest. `listed`: the pickup is a row of its own, so its drop and gain stand there. */
function sitRest(alert: WaiverAlert, hasMoves: boolean, listed: boolean): string {
  const move = alert.replacement;
  if (move === null) return hasMoves ? "" : "No free agent is worth a claim right now.";
  if (listed) return mustSit(alert) ? "" : `Best pickup: ${move.add.name}.`;
  const drop =
    move.drop !== null
      ? `, dropping ${move.drop.name}`
      : move.toIr
        ? `, moving ${move.toIr.name} to IR`
        : "";
  const limit = limitText(move.overLimit, move.add);
  return `Best pickup: ${move.add.name}${drop}, +${move.gain.toFixed(1)} pts ${gainWeeks(move)}${nextWeek(move)}.${limit && ` ${limit}`}`;
}

/** A free player rising fast: how many added him, and that he is worth a claim. */
function claimText(alert: WaiverAlert): string {
  const adds = alert.adds === null ? "" : ` (${alert.adds.toLocaleString("en-US")} adds today)`;
  const limit = limitText(alert.overLimit, alert.player);
  const later = alert.pointsAtStake < 0.05 && alert.weeks <= 1 ? " for later weeks" : "";
  return `Free in your league and rising fast${adds}: worth a claim${later}.${limit && ` ${limit}`}`;
}

/** The sentence for a player in doubt. */
function watchFor(alert: WaiverAlert, benched: boolean): string {
  if (alert.bestBall === true) return "Sleeper counts your best lineup by itself.";
  return watchText(alert.inLineup, benched, alert.inSetLineup, alert.inactivesOut);
}

/** What to do about it, in a sentence. `benched`: the best lineup shown leaves him out.
 * `hasMoves`: the page lists at least one pickup. `listed`: the pickup for him is one.
 * `addsOff`: nobody can be added here, so no pickup is spoken of. */
export function actionText(
  alert: WaiverAlert,
  benched = false,
  hasMoves = false,
  listed = false,
  addsOff = false,
): string {
  switch (alert.action) {
    case "replace":
    case "sit":
      return addsOff
        ? sitFirst(alert)
        : `${sitFirst(alert)} ${sitRest(alert, hasMoves, listed)}`.trim();
    case "watch":
      return watchFor(alert, benched);
    case "played":
      return "His team's game has started, so only the weeks after this one count.";
    case "claim":
      return claimText(alert);
  }
}
