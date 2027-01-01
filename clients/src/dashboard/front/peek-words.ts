/**
 * "See your league": every sentence the card says, in one place. They state what the
 * league's own numbers are and never what Handcuff would have done with them.
 */
import type { AllPlay, SeasonFacts, WeekFact } from "./peek-facts";
import type { LeagueStatus, PeekDraft, ReadProblem } from "./peek-read";

export const PEEK_LABEL = "See your own league first";
export const PEEK_FIELD = "Sleeper username";
export const PEEK_BUTTON = "See my league";
/** True as long as the card asks only Sleeper: nothing typed here is sent to our server. */
export const PEEK_PROMISE = "No account needed. Your browser asks Sleeper, not us.";
export const PEEK_SAMPLE = "See a sample league";
/** ESPN leagues come through the extension: its page says how, on a phone too. */
export const PEEK_ESPN = "On ESPN? Start here";
export const PEEK_SAMPLE_NOTE = "A sample league with made-up teams.";
export const WALK_SAMPLE = "Walk through this league";
export const PEEK_WAITING = "Asking Sleeper for your leagues…";
export const PEEK_LEAGUE_WAITING = "Reading your league…";
export const PEEK_NO_TEAM = "You have no team in this league.";

export const PROBLEM_WORDS: Record<ReadProblem, string> = {
  "unknown-user":
    "Sleeper has no user by that name. It's the name on your Sleeper profile, not your team's name.",
  offline: "Couldn't reach Sleeper. Check your signal and try again.",
  busy: "Sleeper is busy right now. Try again in a minute.",
};

export const ESPN_TYPED =
  "That's an ESPN league. ESPN keeps leagues private, so it takes our Chrome extension. Tap “On ESPN? Start here” below.";
export const LINK_TYPED = "Type your Sleeper username, not a link.";

export function noLeagues(name: string): string {
  return `${name} has no Sleeper leagues this season or last.`;
}

export function ordinal(n: number): string {
  const tens = n % 100;
  if (tens >= 11 && tens <= 13) return `${n}th`;
  return `${n}${["th", "st", "nd", "rd"][n % 10] ?? "th"}`;
}

export const points = (value: number): string =>
  value.toLocaleString("en-US", { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const round = (value: number): string => Math.round(value).toLocaleString("en-US");

export function record(wins: number, losses: number, ties: number): string {
  return ties > 0 ? `${wins}-${losses}-${ties}` : `${wins}-${losses}`;
}

export function cardTitle(status: LeagueStatus, season: string, thisSeason: boolean): string {
  if (status === "pre_draft" || status === "drafting") return "Your draft";
  if (status === "complete" || !thisSeason) return `Your ${season} season`;
  return status === "post_season" ? "Your regular season" : "Your season so far";
}

export function placeLine(facts: SeasonFacts): string {
  return `${ordinal(facts.place)} of ${facts.teams}`;
}

/** A guillotine league has no wins or places: only who is still in. */
export function choppedLine(chopped: { readonly outWeek: number | null }): string {
  return chopped.outWeek === null ? "Still in" : `Out in week ${chopped.outWeek}`;
}

export function pointsLine(facts: SeasonFacts): string {
  const rank = facts.pointsRank === 1 ? "the most" : `${ordinal(facts.pointsRank)} most`;
  return `${points(facts.points)} points, ${rank} in the league.`;
}

export function allPlayLine(allPlay: AllPlay): string {
  const rank = allPlay.rank === 1 ? "the best" : `${ordinal(allPlay.rank)} best`;
  return `Against every team, every week: ${record(allPlay.wins, allPlay.losses, allPlay.ties)}, ${rank} in the league.`;
}

/** Under one win either way is no story. */
export function luckLine(allPlay: AllPlay): string {
  const size = Math.abs(allPlay.luck);
  if (size < 0.95) return "Your record is about what your scoring earned.";
  const wins = size.toFixed(1) === "1.0" ? "1 win" : `${size.toFixed(1)} wins`;
  return allPlay.luck < 0
    ? `Your schedule cost you about ${wins}.`
    : `Your schedule gave you about ${wins}.`;
}

export const LUCK_TITLE = "Schedule luck, every team";
export const LUCK_NOTE =
  "Wins above or below what each team's scoring earned against the whole league. Not your team? Tap yours.";

/** "+1.8", "−2.4", "0.0": wins the schedule gave or cost. */
export function luckNumber(luck: number): string {
  const text = Math.abs(luck).toFixed(1);
  if (text === "0.0") return text;
  return `${luck > 0 ? "+" : "−"}${text}`;
}

export function luckRowLabel(name: string, luck: number): string {
  const text = Math.abs(luck).toFixed(1);
  if (text === "0.0") return `${name}: a record about what its scoring earned. Show this team.`;
  return `${name}: the schedule ${luck > 0 ? "gave" : "cost"} about ${text} wins. Show this team.`;
}

export const SHARE_BUTTON = "Share with your league";
export const SHARE_COPIED = "Link copied. It opens this league's numbers, read from Sleeper.";
export const SHARE_FAILED = "Couldn't copy the link. Copy this page's address instead.";
export function shareText(league: string): string {
  return `${league}: who the schedule helped, and who it hurt.`;
}

export function benchLine(bench: NonNullable<SeasonFacts["bench"]>): string {
  return `${round(bench.left)} points left on your bench. The league average is ${round(bench.leagueAverage)}.`;
}
export const BENCH_NOTE = "Sleeper's count of what your best lineup each week would have scored.";

const TIMES = ["", "once", "twice"];
export function bestLine(best: WeekFact, topScores: number): string {
  const first = `Best week: week ${best.week}, ${points(best.points)} points.`;
  if (topScores === 0) return first;
  return `${first} You had the league's top score ${TIMES[topScores] ?? `${topScores} times`}.`;
}

export function chartLabel(weeks: readonly WeekFact[]): string {
  const played = weeks.filter((week) => week.result !== null);
  const won = played.filter((week) => week.result === "won").length;
  const results = played.length === 0 ? "" : ` Won ${won} of ${played.length}.`;
  return `Your score each week, ${weeks.length} weeks.${results}`;
}

/** Green and red look alike to some eyes: the line above or below the bar says it too. */
export const CHART_KEY = "Bars are your score, green for a win. The line is your opponent's.";

/** For weeks without an opponent (a guillotine league): no colors or line to explain. */
export const SCORES_KEY = "Bars are your score each week.";

export function weekTitle(week: WeekFact): string {
  const versus = week.against === null ? "" : `, ${week.result} against ${points(week.against)}`;
  return `Week ${week.week}: ${points(week.points)}${versus}`;
}

export function nowTitle(week: number, playoffs: boolean): string {
  return playoffs ? `Week ${week}, playoffs` : `Week ${week}`;
}

/** Before the week's first point: two zeros and a row of them say nothing. */
export const NOW_WAITING = "No points scored yet.";

const DRAFT_KIND: Record<string, string> = {
  snake: "Snake draft",
  auction: "Auction draft",
  linear: "Linear draft",
};

export function draftWhen(draft: PeekDraft, locale?: string): string {
  if (draft.status === "drafting") return "Drafting now";
  if (draft.startTime === null) return "No date yet";
  return new Date(draft.startTime).toLocaleString(locale, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

export function draftDetails(draft: PeekDraft): string {
  const parts = [DRAFT_KIND[draft.type] ?? "Draft"];
  if (draft.rounds !== null && draft.rounds > 0) parts.push(`${draft.rounds} rounds`);
  if (draft.teams !== null && draft.teams > 0) parts.push(`${draft.teams} teams`);
  return `${parts.join(", ")}.`;
}

export function draftSlot(draft: PeekDraft): string {
  if (draft.type === "auction") return "Everyone bids, so there is no pick order.";
  return draft.slot === null ? "The pick order isn't set yet." : `You pick ${ordinal(draft.slot)}.`;
}

/** What Handcuff does from here: its purpose, in the front page's own words. */
export function bridge(status: LeagueStatus, thisSeason: boolean): string {
  if (status === "pre_draft" || status === "drafting")
    return "On draft night Handcuff sits beside your draft: who to take now, and who will probably still be there at your next pick.";
  if (status === "complete" || !thisSeason)
    return "Next season Handcuff starts at your draft, then stays for your lineup, waivers and trades.";
  return "Handcuff adds your chance to win this week, the lineup swaps worth making, and a phone alert before kickoff when something needs a change.";
}
export const BRIDGE_TITLE = "What Handcuff adds";
