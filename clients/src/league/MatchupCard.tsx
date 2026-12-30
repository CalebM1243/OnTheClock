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

import type { LineupOut } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { RISE, SETTLE, useMove } from "../ui/motion";
import { TeamTap } from "./TeamTap";
import { BothContext, hasBoth } from "./both";
import { ownName } from "./names";
import { playoffWords } from "./playoff-week";
import { ChanceContext, type Look, looksToday, type Moved, movedSince } from "./chance-seen";
import { ChanceDay } from "./KeptLine";
import { standingLine, type Site } from "./guillotine-week";
import { chance } from "./lineup-words";
import {
  barChances,
  canStillFill,
  changedChance,
  gapLine,
  leadOf,
  leftLine,
  oddsSentence,
  oldScores,
  ourCount,
  resultText,
  type SideNumber,
  sideNumbers,
  type Stage,
  stageOf,
  withRound,
} from "./matchup-words";
import { needOf } from "./need";
import { NearLine } from "./NearLine";
import { NeedLine } from "./NeedLine";
import { useShort } from "./two-columns";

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

const STAGE_WORDS: Readonly<Record<Stage, string | null>> = {
  before: null,
  live: "Live",
  read: "Scores so far",
  final: "Final",
};

function Side(
  props: SideNumber & {
    readonly name: string;
    readonly you?: boolean;
    /** The team's number, for its disc's color; none from an older server. */
    readonly team?: string | undefined;
  },
): JSX.Element {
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
  const { opponent } = lineup;
  const { mine, theirs } = sideNumbers(lineup, stage);
  return (
    <div class="otl-msides">
      <Side name={lineup.team} {...mine} team={lineup.teamId} you />
      {opponent !== null && (
        <>
          <span class="otl-vs" aria-hidden="true">
            vs
          </span>
          <Side name={opponent} {...theirs} team={lineup.opponentId} />
        </>
      )}
    </div>
  );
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
