/**
 * The matchup at the top of This week (and of Lineup): who you play, what each side is
 * projected to score (their real scores once games start), and the chance to win as a bar.
 * It shows only what is known: no
 * opponent, no odds (`noOdds`), a guillotine league or a knocked-out team each leave out
 * what they lack, and never print "null" or an empty bar.
 */
import { TapName } from "../player/Tap";
import { teamFill, teamLetters } from "../site/TeamDisc";
import type { ComponentChildren, JSX } from "preact";
import { useContext } from "preact/hooks";

import type { LineupLiveOut, LineupNameOut, LineupOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { RISE, SETTLE, useMove } from "../ui/motion";
import { TeamTap } from "./TeamTap";
import { BothContext, hasBoth } from "./both";
import { ownName } from "./names";
import { playoffWords, roundResult } from "./playoff-week";
import { ChanceContext, type Look, looksToday, type Moved, movedSince } from "./chance-seen";
import { ChanceDay } from "./KeptLine";
import { aimWords, isSettled, standingLine, type Site } from "./guillotine-week";
import { chance } from "./lineup-words";
import { needOf } from "./need";
import { NearLine } from "./NearLine";
import { NeedLine } from "./NeedLine";
import { dayAndTime } from "./move-row";
import { useShort } from "./two-columns";
import { shortName } from "../core/short-name";

/** The sentence under the bar: the chance now, and once the lineup changes are made. */
/** "under 1%" opens a sentence here, so it starts with a capital. */
const opening = (value: number): string => {
  const words = chance(value);
  return words.charAt(0).toUpperCase() + words.slice(1);
};

/** The chance with the lineup changes made, in words; `null` when there is nothing to make
 * or the words would be the ones already said (issue #1530). */
function changedChance(lineup: LineupOut, changes: number): string | null {
  const { survive } = lineup;
  const set = survive ? survive.chanceSet : lineup.oddsSet;
  const best = survive ? survive.chanceBest : lineup.oddsBest;
  if (changes === 0 || set === null || best === null) return null;
  return chance(best) === chance(set) ? null : opening(best);
}

/** The two sentences under the bar, and the first number in them (shown bold). `pickup`: a
 * spot nobody on the bench fits has a pickup listed, which the second chance leaves out. */
export function oddsSentence(lineup: LineupOut, changes: number, pickup = false): string | null {
  const once =
    changes === 1
      ? "once you make the lineup change"
      : `once you make the ${changes} lineup changes`;
  const changed = changedChance(lineup, changes);
  const more = changed === null ? "" : ` ${changed} ${once}${pickup ? ", before any pickup" : ""}.`;
  const { survive } = lineup;
  if (survive) {
    if (survive.teamsLeft < 2 || isSettled(survive)) return null;
    return `${opening(survive.chanceSet)} to ${aimWords(survive)}.${more}`;
  }
  if (lineup.oddsSet === null || lineup.oddsBest === null) return null;
  return `${opening(lineup.oddsSet)} to win this week.${more}`;
}

/** Where the first number ends: "58%", "Under 1%". */

/** The two chances the bar draws: now, and with the changes made (never lower than now). */
export function barChances(lineup: LineupOut): { now: number; best: number } | null {
  const { survive } = lineup;
  const [now, best] = survive
    ? survive.teamsLeft < 2 || isSettled(survive)
      ? [null, null]
      : [survive.chanceSet, survive.chanceBest]
    : [lineup.oddsSet, lineup.oddsBest];
  if (now === null || best === null) return null;
  const clamp = (v: number): number => Math.min(1, Math.max(0, v));
  return { now: clamp(now), best: Math.max(clamp(now), clamp(best)) };
}

/** The chance as a field: your share from your end, what the changes add in green, the rest
 * theirs. The sentence under it says the same, so it is hidden from screen readers. */
function ChanceBar(props: {
  readonly bar: { readonly now: number; readonly best: number } | null;
  /** No one opponent, so no mark for an even game. */
  readonly solo: boolean;
  readonly moved: Moved | null;
}): JSX.Element | null {
  const { bar, moved } = props;
  if (bar === null) return null;
  return (
    <div class="otl-chance" data-solo={props.solo ? "true" : undefined} aria-hidden="true">
      <span class="otl-chance-now" style={{ width: `${(bar.now * 100).toFixed(1)}%` }} />
      {bar.best > bar.now && (
        <span
          class="otl-chance-gain"
          style={{ width: `${((bar.best - bar.now) * 100).toFixed(1)}%` }}
        />
      )}
      {moved !== null && (
        <span
          class="otl-chance-moved"
          data-up={moved.up}
          style={{
            left: `${(Math.min(moved.from, moved.to) * 100).toFixed(1)}%`,
            width: `${(Math.abs(moved.to - moved.from) * 100).toFixed(1)}%`,
          }}
        />
      )}
    </div>
  );
}

/** Whether either side can still replace a starter who was ruled out, though nobody set is
 * left to play. Yours: his game is still to come (the server drops him from `holes` at his
 * kickoff). Theirs: a bench player who hasn't started fits (`oddsIfTheyFix`). */
const canStillFill = (lineup: LineupOut): boolean =>
  lineup.oddsIfTheyFix !== null ||
  lineup.holes.some((hole) => typeof hole.player?.kickoff === "string");

/** Where the week stands: "before" (nothing scored, or not known), "live" (games under way),
 * "read" (scores as of an older ESPN read) or "final" (nobody on either side left to play, or to
 * replace). */
export type Stage = "before" | "live" | "read" | "final";

export function stageOf(lineup: LineupOut): Stage {
  const { live, survive } = lineup;
  if (survive && isSettled(survive)) return "final";
  if (live === undefined || live === null || !live.known) return "before";
  if (live.unscored || live.ended) return "read";
  if (lineup.opponent === null || live.left !== 0 || live.opponentLeft !== 0) return "live";
  if (canStillFill(lineup)) return "live";
  // A matchup that has an opponent but no odds lasts two weeks, and these are one week's
  // scores: nobody has won yet.
  return lineup.noOdds === null ? "final" : "read";
}

/** The chance shown counts their empty spot as staying empty, so say what filling it does.
 * The server works that out with your own changes made, so it is set beside the chance with
 * them, and says so (issue #1625); "" when nobody has a gap, or filling it changes no word. */
export function gapLine(lineup: LineupOut, changes: number): string {
  const { survive } = lineup;
  if (survive && (survive.teamsLeft < 2 || isSettled(survive))) return "";
  const best = survive ? survive.chanceBest : lineup.oddsBest;
  const filled = survive ? survive.chanceIfTheyFix : lineup.oddsIfTheyFix;
  if (best === null || filled === null || chance(filled) === chance(best)) return "";
  if (changes > 0) {
    return `${opening(filled)} if ${survive ? "every lineup is" : "both lineups are"} fixed.`;
  }
  return `${opening(filled)} if ${survive ? "rivals fill their gaps" : "they fill their gap"}.`;
}

/** "You won by 5.8." once nobody is left to play; null before, or without their score. */
export function resultText(lineup: LineupOut): string | null {
  const { live } = lineup;
  if (stageOf(lineup) !== "final" || !live || live.opponentPoints === null) return null;
  const margin = live.points - live.opponentPoints;
  if (Math.abs(margin) < 0.005) return "You tied.";
  // Two digits when one would read "by 0.0".
  const by = Math.abs(margin).toFixed(Math.abs(margin) < 0.05 ? 2 : 1);
  return `You ${margin > 0 ? "won" : "lost"} by ${by}.`;
}

/** With more than this to play on a side, the line counts them instead of naming them. */
const NAMED = 3;

/** "J. Williams, J. Bates", or `null` when there are too many or they aren't all named. */
function named(side: readonly LineupNameOut[] | undefined, count: number): string | null {
  if (count > NAMED || side?.length !== count) return null;
  // A name stays on one line: "J." alone at the end of one reads as a slip.
  return side
    .map(({ name, position }) => shortName(name, position).replaceAll(" ", "\u00a0"))
    .join(", ");
}

/** A sentence's full stop, which "Jr." brings with it. */
const stopped = (words: string): string => (words.endsWith(".") ? words : `${words}.`);

/** {@link leftLine} by name, for the last few of both sides; `null` where counts say it. */
function namesLine(live: LineupLiveOut): string | null {
  const theirCount = live.opponentLeft;
  const yours = named(live.leftNames, live.left);
  const theirs = theirCount === null ? "" : named(live.opponentLeftNames, theirCount);
  if (yours === null || theirs === null) return null;
  if (theirCount === null) return stopped(`Still to play: ${yours}`);
  if (theirCount === 0) return stopped(`They are done. Still to play: ${yours}`);
  if (live.left > 0) return `${stopped(`Still to play: ${yours}`)} ${stopped(`Theirs: ${theirs}`)}`;
  return `You are done. ${stopped(`Theirs still to play: ${theirs}`)}`;
}

/** How much football each side still has, from the real game clocks: "Minutes left: 142
 * yours, 300 theirs." Four players in the fourth quarter are not four who haven't kicked
 * off, and the count alone can't say so. `null` when the server sent no minutes (a clock
 * it couldn't read, an ESPN league), or nobody has any. */
export function minutesLine(live: LineupLiveOut): string | null {
  const mine = live.minutesLeft ?? 0;
  const theirs = live.opponentMinutesLeft ?? 0;
  if (live.minutesLeft === undefined && live.left > 0) return null;
  if (live.opponentMinutesLeft === undefined && Boolean(live.opponentLeft)) return null;
  if (mine > 0 && theirs > 0) return `Minutes left: ${mine} yours, ${theirs} theirs.`;
  const only = Math.max(mine, theirs);
  return only > 0 ? `${only} ${only === 1 ? "minute" : "minutes"} left.` : null;
}

/** The counts where the names don't say it. With both sides still playing the minutes
 * stand beside each count, "4 of yours (142 min) and 5 of theirs (300 min) left."; `end`
 * is the minutes as their own sentence for every other line. */
function countLine(lineup: LineupOut, live: LineupLiveOut, end: string): string {
  const yours = `${live.left} of yours`;
  if (live.opponentLeft === null) return `${yours} left.${end}`;
  if (live.opponentLeft === 0) return `They are done. ${yours} left.${end}`;
  if (live.left === 0 && lineup.best.every(({ player }) => player === null))
    return `Nobody is in your lineup. ${live.opponentLeft} of theirs left.${end}`;
  if (live.left === 0) return `You are done. ${live.opponentLeft} of theirs left.${end}`;
  const { minutesLeft: mine, opponentMinutesLeft: theirs } = live;
  return mine && theirs
    ? `${yours} (${mine} min) and ${live.opponentLeft} of theirs (${theirs} min) left.`
    : `${yours} and ${live.opponentLeft} of theirs left.`;
}

/** What a game that hasn't begun has to play. */
const GAME_MINUTES = 60;

/** One line on a phone, and beside how the chance has moved: the men, "9 of yours, 8 of
 * theirs left", and the minutes once somebody's game is on, when the men alone no longer say
 * it: "3 of yours (97 min), 4 of theirs (180 min) left". `null` where only the long line
 * will do. */
function briefLine(live: LineupLiveOut): string | null {
  const { left, opponentLeft } = live;
  if (namesLine(live) !== null || !opponentLeft || left === 0) return null;
  const { minutesLeft: mine, opponentMinutesLeft: theirs } = live;
  const begun = mine && theirs && mine + theirs < (left + opponentLeft) * GAME_MINUTES;
  return begun
    ? `${left} of yours (${mine} min), ${opponentLeft} of theirs (${theirs} min) left`
    : `${left} of yours, ${opponentLeft} of theirs left`;
}

/** Who still has some of his game to play: their names once few are left, else "8 of yours and
 * 8 of theirs left", with the minutes of play that is; "" when nobody has, or before games
 * start. `short`: beside how the chance has moved. `phone`: a narrow page, where the line
 * shares its row with a link. */
export function leftLine(lineup: LineupOut, short = false, phone = false): string {
  const { live } = lineup;
  if (!live || (live.left === 0 && !live.opponentLeft)) return "";
  const brief = short || phone ? briefLine(live) : null;
  if (brief !== null) return brief;
  const minutes = minutesLine(live);
  const end = minutes === null ? "" : ` ${minutes}`;
  const names = namesLine(live);
  return names === null ? countLine(lineup, live, end) : `${names}${end}`;
}

/** Who is ahead while games are on: "You lead by 1.8". `null` without both scores, or before
 * anybody has one. */
export function leadOf(lineup: LineupOut): { words: string; ahead: boolean | null } | null {
  const { live, opponent } = lineup;
  if (stageOf(lineup) !== "live" || opponent === null || !live) return null;
  const theirs = live.opponentPoints;
  if (theirs === null || (live.points === 0 && theirs === 0)) return null;
  // Between the scores as shown: 60.04 and 59.96 both read 60.0.
  const shown = (points: number): number => Number(points.toFixed(1));
  const by = shown(live.points) - shown(theirs);
  if (Math.abs(by) < 0.05) return { words: "Tied", ahead: null };
  return by > 0
    ? { words: `You lead by ${by.toFixed(1)}`, ahead: true }
    : { words: `Behind by ${(-by).toFixed(1)}`, ahead: false };
}

const STAGE_WORDS: Readonly<Record<Stage, string | null>> = {
  before: null,
  live: "Live",
  read: "Scores so far",
  final: "Final",
};

function Side(props: {
  readonly name: string;
  /** The big number: the score once there is one, else the projection. */
  readonly points: number | null;
  readonly under: string | null;
  readonly you?: boolean;
  /** The team's number, for its disc's color; none from an older server. */
  readonly team?: string | undefined;
}): JSX.Element {
  const { name, points, under } = props;
  // Your own side reads "You", with the circle of the team's name, as on Your leagues.
  const shown = props.you === true ? ownName(name) : name;
  // A score that changes while the page is open rises into its place, never one just read.
  const score = useMove<HTMLSpanElement>(points, RISE);
  const crest = (
    <span
      class="otl-crest"
      data-letters={teamLetters(name)}
      style={props.team ? { background: teamFill(Number(props.team)), color: "#fff" } : undefined}
      aria-hidden="true"
    />
  );
  return (
    <div class="otl-mside" data-you={props.you === true}>
      {props.team ? <TeamTap team={Number(props.team)} name={name} disc={crest} alone /> : crest}
      <span class="otl-mside-name">{shown}</span>
      {points !== null && (
        <span ref={score} class="otl-mside-pts">
          {points.toFixed(1)}
        </span>
      )}
      {points !== null && under !== null && <span class="otl-mside-under">{under}</span>}
    </div>
  );
}

/** Both sides with their numbers: scores once games have started, projections before. */
function Sides(props: { readonly lineup: LineupOut; readonly stage: Stage }): JSX.Element {
  const { lineup, stage } = props;
  const { live, opponent } = lineup;
  const projected = lineup.best.length > 0 && lineup.startersKnown;
  const scored = stage === "before" ? null : (live ?? null);
  const under = (points: number | null): string | null =>
    scored === null
      ? "projected"
      : stage === "final" || !projected || points === null
        ? null
        : `projected ${points.toFixed(1)}`;
  const side = (score: number | null | undefined, points: number | null): number | null =>
    scored === null ? (projected ? points : null) : (score ?? null);
  return (
    <div class="otl-msides">
      <Side
        name={lineup.team}
        points={side(live?.points, lineup.pointsSet)}
        under={under(lineup.pointsSet)}
        team={lineup.teamId}
        you
      />
      {opponent !== null && (
        <>
          <span class="otl-vs" aria-hidden="true">
            vs
          </span>
          <Side
            name={opponent}
            points={side(live?.opponentPoints, lineup.opponentPoints)}
            under={under(lineup.opponentPoints)}
            team={lineup.opponentId}
          />
        </>
      )}
    </div>
  );
}

/** The result with what it means in the playoffs. The title and second place lead it, the
 * way on ("You're through to the final.") follows. */
function withRound(lineup: LineupOut, result: string): string {
  const won = result.startsWith("You won");
  const round = result === "You tied." ? null : roundResult(lineup, won);
  if (round === null) return result;
  return lineup.playoffs?.round === "final"
    ? `${round} ${result.replace(/^You w/, "W").replace(/^You l/, "L")}`
    : `${result} ${round}`;
}

/** Who has done most to move the chance since then ("Tony Pollard +8.4"), and how far it has
 * come. Heard as the end of the chance's own sentence. */
function Move({ moved, held }: { readonly moved: Moved; readonly held: boolean }): JSX.Element {
  const { who, up } = moved;
  return (
    <>
      {who !== null && (
        <span class="otl-scorer" data-held={held} aria-hidden={who.player === undefined}>
          <span class="otl-scorer-name">
            {who.player === undefined ? (
              who.name
            ) : (
              <TapName player={{ ...who.player, name: who.name }} />
            )}
          </span>
          {/* The sentence the screen reader hears has the figure already. */}
          <span data-up={up} aria-hidden="true">{`+${who.by.toFixed(1)}`}</span>
        </span>
      )}
      <span class="otl-moved" data-up={up} data-held={held} aria-hidden="true">
        {movedWords(moved)}
      </span>
    </>
  );
}

/** What the line under the bar says, parted after what leads it: the chance itself, or the
 * first sentence of the result ("You won by 5.8."). */
function said(
  lineup: LineupOut,
  changes: number,
  pickup: boolean,
): { readonly first: string; readonly rest: string } | null {
  const result = resultText(lineup);
  const sentence =
    result === null ? oddsSentence(lineup, changes, pickup) : withRound(lineup, result);
  if (sentence === null) return null;
  const end = sentence.indexOf(result === null ? "%" : ". ") + 1 || sentence.length;
  return { first: sentence.slice(0, end), rest: sentence.slice(end) };
}

/** The one line under the bar: the result once it is over, else the chance, with how far
 * it has moved at the right where there is room, else on its own line. */
function Verdict(props: {
  readonly lineup: LineupOut;
  readonly changes: number;
  readonly pickup: boolean;
  /** ", up from 58% at noon": the end of the first sentence, for a screen reader. */
  readonly heard: string;
  readonly moved: Moved | null;
  /** The move only keeps its room (an answer from the last visit). */
  readonly held: boolean;
}): JSX.Element | null {
  const { heard, moved } = props;
  const words = said(props.lineup, props.changes, props.pickup);
  const lead = useMove<HTMLElement>(words?.first, RISE);
  if (words === null) return null;
  // What the changes would make it stands on its own line, in green.
  const { first, rest } = words;
  const split = rest.indexOf(". ") + 1 || rest.length;
  return (
    <p class="otl-odds-line" data-moved={moved !== null || undefined}>
      <span class="otl-odds-said">
        <strong ref={lead}>{first}</strong>
        {heard === "" ? (
          rest.slice(0, split)
        ) : (
          <>
            {rest.slice(0, split).replace(/\.$/, "")}
            <span class="ot-sr">{heard}</span>.
          </>
        )}
      </span>
      {moved !== null && <Move moved={moved} held={props.held} />}
      {split < rest.length && <span class="otl-odds-more">{rest.slice(split)}</span>}
    </p>
  );
}

/** A win or a lead lights the card, a loss or being behind leaves it plain; a tie, or a week
 * without scores, neither. The title fills it. */
function litMarks(
  lineup: LineupOut,
  held: boolean,
): { "data-won"?: boolean; "data-ahead"?: boolean; "data-title"?: true } {
  const result = resultText(lineup);
  if (result === null) {
    const ahead = held ? null : (leadOf(lineup)?.ahead ?? null);
    return ahead === null ? {} : { "data-ahead": ahead };
  }
  if (result === "You tied.") return {};
  const won = result.startsWith("You won");
  const { playoffs } = lineup;
  const title = won && playoffs?.round === "final" && playoffs.state === "in";
  return { "data-won": won, ...(title ? { "data-title": true } : {}) };
}

type Bar = ReturnType<typeof barChances>;

/** The bar's two parts, the green one only where a sentence says what it is. */
function shownBar(lineup: LineupOut, changes: number): Bar {
  const bar = barChances(lineup);
  return bar === null || changedChance(lineup, changes) !== null ? bar : { ...bar, best: bar.now };
}

/** "up from 58% at noon" */
const movedWords = (moved: Moved): string =>
  `${moved.up ? "up" : "down"} from ${chance(moved.from)} at ${moved.at}`;

/** The same for a screen reader, with who did most: ", with 8.4 more from Tony Pollard". */
const heardWords = (moved: Moved): string =>
  `, ${movedWords(moved)}${
    moved.who === null ? "" : `, with ${moved.who.by.toFixed(1)} more from ${moved.who.name}`
  }`;

/** How far the chance has come since today's first look. `held`: an answer kept from the
 * last visit, whose move only keeps its room, so the card doesn't jump when the new one is in.
 * Not said beside the green "with changes" part, after the last game, or of an older read. */
function useMoved(lineup: LineupOut, bar: Bar, stage: Stage, kept: boolean) {
  const whose = useContext(ChanceContext);
  if (bar === null || stage === "final" || stage === "read")
    return { moved: null, shown: null, held: false, looks: endLooks(whose, lineup, stage) };
  const found = movedSince(whose, lineup, bar.now, undefined, !kept);
  const looks = looksToday(whose, lineup, bar.now, undefined, !kept);
  const moved = bar.best > bar.now ? null : found;
  return { moved, shown: kept ? null : moved, held: kept, looks };
}

/** The day's looks once the last game is over, ending where it ended: all, nothing or even. */
function endLooks(
  whose: Parameters<typeof looksToday>[0],
  lineup: LineupOut,
  stage: Stage,
): readonly Look[] {
  const { live } = lineup;
  if (stage !== "final" || !live || live.opponentPoints === null) return [];
  const margin = live.points - live.opponentPoints;
  return looksToday(whose, lineup, Math.abs(margin) < 0.005 ? 0.5 : margin > 0 ? 1 : 0);
}

/** The tag's few words. With no score known the card's big numbers are projections, so they
 * aren't called scores. */
function oldWords(known: boolean, read: string): string {
  if (read === "") return known ? "Older scores" : "Older read";
  return known ? `Scores from ${read}` : `Last read ${read}`;
}

/** Once games have begun or ended since ESPN was read: "Scores from Sun 11:22 AM", or "Last
 * read Sat 7:20 PM" when nobody had scored by then, and the whole sentence for it; `null` while
 * the scores are current. */
export function oldScores(lineup: LineupOut): { words: string; said: string } | null {
  const { live } = lineup;
  if (!live || (!live.unscored && !live.ended) || stageOf(lineup) === "final") return null;
  const read = live.asOf === null ? "" : dayAndTime(live.asOf);
  return {
    words: oldWords(live.known, read),
    said:
      `Games have ${live.unscored ? "started" : "ended"} since ESPN was read` +
      `${read === "" ? "" : ` (${read})`}, so ${live.unscored ? "their" : "their final"} scores ` +
      "aren't counted. Open the league on ESPN on your computer to see them.",
  };
}

/** An ESPN league between two reads of ESPN: the scores are our own count from the week's live
 * stats, and the page says so. The tag's few words and the whole sentence; `null` when the
 * scores are the league's own. */
export function ourCount(lineup: LineupOut): { words: string; said: string } | null {
  const since = lineup.live?.countedSince;
  if (typeof since !== "string" || stageOf(lineup) === "before") return null;
  const read = dayAndTime(since);
  return {
    words: "Our count",
    said:
      `Scores since ESPN was read (${read}) are our own count from the live stats, in your ` +
      "league's scoring. ESPN's numbers replace them the next time the league is open on " +
      "ESPN on your computer. A stat correction can make the two differ for a moment.",
  };
}

/** Beside the stage: these scores are ours, not ESPN's. */
function CountTag({ lineup }: { readonly lineup: LineupOut }): JSX.Element | null {
  const ours = ourCount(lineup);
  if (ours === null) return null;
  return (
    <span class="otl-counted" data-our-count>
      <span aria-hidden="true">{ours.words}</span>
      <span class="ot-sr">{ours.said}</span>
    </span>
  );
}

/** At the top of "About these numbers": whose count the scores are, and on a phone, where the
 * stage tag only says how old ESPN's scores are, the sentence for that (issue #1716). */
export function ScoresNote({ lineup }: { readonly lineup: LineupOut | null }): JSX.Element | null {
  const short = useShort();
  if (lineup === null) return null;
  const said = ourCount(lineup)?.said ?? (short ? oldScores(lineup)?.said : undefined);
  return said === undefined ? null : <p data-scores-note>{said}</p>;
}

/** What stage the games are at; while they are on, who is ahead, which says that they are. */
function StageTag(props: {
  readonly lineup: LineupOut;
  readonly stage: Stage;
  /** It keeps its room without being seen, so the heading doesn't move when it comes. */
  readonly held: boolean;
}): JSX.Element | null {
  const lead = leadOf(props.lineup);
  const short = useShort();
  const old = short ? oldScores(props.lineup) : null;
  const words = lead?.words ?? old?.words ?? STAGE_WORDS[props.stage];
  // It settles into place when the lead changes hands.
  const tag = useMove<HTMLSpanElement>(lead?.ahead, lead === null ? null : SETTLE);
  if (words === null) return null;
  return (
    <span
      ref={tag}
      class="otl-stage"
      data-ahead={lead?.ahead ?? undefined}
      {...(props.held ? { "data-held": true, "aria-hidden": "true" } : {})}
      data-read={old !== null || undefined}
    >
      {lead !== null && <span class="ot-sr">Live. </span>}
      {old === null ? (
        words
      ) : (
        <>
          <span aria-hidden="true">{words}</span>
          <span class="ot-sr">{old.said}</span>
        </>
      )}
    </span>
  );
}

/** The way to both lineups. Its touch area is the whole card. */
function SeeBoth(props: { readonly lineup: LineupOut }): JSX.Element | null {
  const both = useContext(BothContext);
  if (both === null || both.shown || !hasBoth(props.lineup)) return null;
  return (
    <button type="button" class="otl-seeboth" data-both-lineups="" onClick={() => both.open()}>
      See both lineups
      <Icon name="chevron-right" />
    </button>
  );
}

/** Why a bye or a lost title run changes what the page asks of you. */
function RoundNote({ of }: { readonly of: ReturnType<typeof playoffWords> }): JSX.Element | null {
  if (!of?.note) return null;
  return <p class="otl-round-note">{of.note}</p>;
}

/** The week, or the tab's title, with its playoff round, and what stage the games are at. */
function Head(props: {
  readonly lineup: LineupOut;
  readonly title: string | undefined;
  readonly stage: Stage;
  /** The stage tag only keeps its room (an answer from the last visit). */
  readonly held: boolean;
  readonly aside: ComponentChildren;
}): JSX.Element {
  const { lineup, title, stage } = props;
  const playoffs = playoffWords(lineup);
  const round = playoffs?.title ?? null;
  return (
    <div class="otl-match-head">
      {title === undefined ? (
        <p class="otl-match-week">
          Week {lineup.week}
          {round !== null && ` · ${round}`}
          {/* On a phone This week drops the word under each number: said once here, unless
              the age of the projections is beside it and says what they are. */}
          {stage === "before" && !props.aside && <span class="otl-match-proj"> · projected</span>}
        </p>
      ) : (
        <h2 id="otl-lineup-title" data-page-heading>
          {title}
          {round !== null && ` · ${round}`}
        </h2>
      )}
      <StageTag lineup={lineup} stage={stage} held={props.held} />
      <CountTag lineup={lineup} />
      {props.aside}
      <RoundNote of={playoffs} />
    </div>
  );
}

/** Who is still to play: what is needed where that can be said, which says it better than
 * the names alone. */
function Left(props: { readonly lineup: LineupOut; readonly moved: boolean }): JSX.Element | null {
  const { lineup, moved } = props;
  const short = useShort();
  const need = needOf(lineup, canStillFill);
  if (need !== null) return <NeedLine need={need} />;
  const left = leftLine(lineup, moved, short);
  if (left === "") return null;
  return (
    // Names take the card's width, with the link under them.
    <p class="otl-note otl-left" data-names={/still to play/i.test(left) || undefined}>
      {left}
    </p>
  );
}

export function MatchupCard(props: {
  readonly lineup: LineupOut;
  readonly changes: number;
  /** The Lineup tab's heading ("Week 16 lineup") in place of the small "Week 16" line. */
  readonly title?: string;
  /** What else the odds leave out, said right under them. */
  readonly scope?: string;
  /** A pickup is listed for a spot nobody on the bench fits. */
  readonly pickup?: boolean;
  /** More lines that belong to the matchup: a gap in their lineup, a note about no odds. */
  readonly children?: ComponentChildren;
  /** Small, at the right end of the heading: costs no height. */
  readonly aside?: ComponentChildren;
  /** The last visit's answer: its scores aren't live until the new one is in. */
  readonly kept?: boolean;
  /** The last visit's numbers: the odds are greyed until new ones are in. */
  readonly old?: boolean;
  /** The league's site, named once a guillotine week is decided. */
  readonly site?: Site | undefined;
  /** On Lineup: the same facts in less height, This week being the page about the score. */
  readonly small?: boolean;
}): JSX.Element {
  const { lineup, changes } = props;
  const stage = stageOf(lineup);
  const gap = stage === "final" ? "" : gapLine(lineup, changes);
  const standing = lineup.survive ? standingLine(lineup.survive, props.site) : null;
  const bar = shownBar(lineup, changes);
  const { moved, shown, held, looks } = useMoved(lineup, bar, stage, props.kept === true);
  return (
    <section
      class="ots-card otl-match"
      data-small={props.small === true ? "true" : undefined}
      data-stage={stage}
      {...litMarks(lineup, props.kept === true)}
      data-old={props.old === true ? "true" : undefined}
      {...(props.title === undefined
        ? { "aria-label": `Week ${lineup.week} matchup` }
        : { "aria-labelledby": "otl-lineup-title" })}
    >
      <Head
        lineup={lineup}
        title={props.title}
        stage={stage}
        held={props.kept === true && stage === "live"}
        aside={props.aside}
      />
      <Sides lineup={lineup} stage={stage} />
      {(stage === "live" || stage === "read") && <NearLine lineup={lineup} />}
      <Verdict
        lineup={lineup}
        changes={changes}
        pickup={props.pickup === true}
        heard={shown === null ? "" : heardWords(shown)}
        moved={moved}
        held={held}
      />
      {stage !== "final" && <ChanceBar bar={bar} solo={Boolean(lineup.survive)} moved={shown} />}
      <ChanceDay
        lineup={lineup}
        looks={looks}
        small={props.small}
        startSaid={shown !== null}
        started={stage !== "before"}
      />
      {standing !== null && <p class="otl-standing">{standing}</p>}
      <Left lineup={lineup} moved={moved !== null} />
      {gap !== "" && <p class="otl-note">{gap}</p>}
      {props.scope !== undefined && props.scope !== "" && <p class="otl-note">{props.scope}</p>}
      {props.children}
      <SeeBoth lineup={lineup} />
    </section>
  );
}
