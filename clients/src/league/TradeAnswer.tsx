/**
 * The answer under "Check a trade": first what the trade does for the person, as one big
 * number, then how often such trades went that way, then each team's own change. How the
 * numbers are made is folded at the end.
 */
import { EVEN_POINTS } from "../core/even";
import type { JSX } from "preact";
import { Tap, withNames } from "../player/Tap";
import { useEffect, useRef } from "preact/hooks";

import type { StartOut, TradeAnalysisOut, TradeSideOut } from "../core/api.gen";
import { listed, unratedWords } from "../core/idp";
import { ShareTrade } from "../share/ShareTrade";
import { TeamTap } from "./TeamTap";
import type { Go } from "./GoLink";
import { More } from "./More";
import { NeedsKey } from "./NeedsKey";
import { Figure, type Tone } from "./TeamRow";
import { signed, type LoadedTrade, type NamedPlayer } from "./trade-load";
import type { OffersState } from "./TradeOffers";
import { Faces, names, teamNumber } from "./TradePieces";
import { SendRow } from "./TradeSend";
import { TheirLoss, theirLoss } from "./TradeTheirLoss";

export function Result(props: {
  readonly result: LoadedTrade;
  /** A tap asked for this answer: it is brought into view. One that came while picking
   * never moves the page. */
  readonly bring?: boolean;
  readonly offers: OffersState;
  /** The person's own team when it is the first side of this trade. */
  readonly mine: string | null;
  /** The person's own team, whichever side it is on (null: not known). */
  readonly you: string | null;
  /** The league on ESPN or Sleeper, where an offer is made. */
  readonly go: Go;
  /** Ask for offers for one player; null (or left out) where the league has no ideas. */
  readonly onFind?: ((player: NamedPlayer) => void) | null;
  /** Shown under the answer in one glance: the players who would bring it closer. */
  readonly closer?: ((analysis: TradeAnalysisOut, you: string | null) => JSX.Element) | undefined;
}): JSX.Element {
  const { result } = props;
  // The answer is below the two sides: bring it into view.
  const shown = useRef<HTMLElement>(null);
  useEffect(() => {
    if (!props.bring) return;
    shown.current?.scrollIntoView?.({ block: "nearest" });
    // The button that asked leaves with the answer: don't let focus fall to the page's top.
    if (document.activeElement === document.body) shown.current?.focus({ preventScroll: true });
  }, [result]);
  if (result.kind === "needs-key") return <NeedsKey wrongKey={result.wrongKey} />;
  if (result.kind !== "ok") {
    return (
      <p class="otd-problem" role="alert">
        {result.message}
      </p>
    );
  }
  const { analysis } = result;
  const you = analysis.sides.some((s) => s.teamId === props.you) ? props.you : null;
  const { unrated, counted } = leftOut(analysis);
  const judged = unrated.length === 0;
  return (
    <section
      ref={shown}
      class="ots-card otl-topcard otl-answer"
      aria-labelledby="otl-trade-result"
      tabIndex={-1}
    >
      <h2 id="otl-trade-result">{judged ? "What this trade changes" : "Not judged"}</h2>
      {judged ? (
        <>
          <Verdict analysis={analysis} you={you} />
          <p class="otl-trade-confidence">{confidenceLine(analysis, you)}</p>
        </>
      ) : (
        <p>
          {withNames(
            unratedWords(unrated),
            analysis.sides.flatMap((side) => side.gets),
          )}
        </p>
      )}
      {props.closer?.(analysis, you)}
      <div class="otl-halves">
        {analysis.sides.map((side) => (
          <SideView
            key={side.teamId}
            side={side}
            weeksCounted={analysis.weeksCounted}
            you={side.teamId === you}
            without={judged ? null : counted ? listed(unrated) : ""}
          />
        ))}
      </div>
      <Next {...props} analysis={analysis} you={you} judged={judged} />
      <ShareTrade analysis={analysis} you={you} />
      {!analysis.byesKnown && counted && (
        <p class="otl-note">
          Byes are missing from the numbers: the season's schedule couldn't be read, so at most next
          week's bye is known.
        </p>
      )}
      <Trust analysis={analysis} judged={judged} espn={props.go.platform === "espn"} />
    </section>
  );
}

/** What to do with the trade: other offers when it asks a lot of the other team, then the
 * way to the league when the person's own team gives in it. */
function Next(props: {
  readonly analysis: TradeAnalysisOut;
  readonly offers: OffersState;
  readonly mine: string | null;
  readonly you: string | null;
  readonly judged: boolean;
  readonly go: Go;
  readonly onFind?: ((player: NamedPlayer) => void) | null;
}): JSX.Element {
  const { analysis, you, judged } = props;
  const first = analysis.sides[0];
  // A trade the other team loses a lot on is not pushed towards the league.
  const costly = judged && theirLoss(analysis, you, EVEN_POINTS) !== null;
  return (
    <>
      {costly && (
        <TheirLoss
          analysis={analysis}
          you={you}
          evenPoints={EVEN_POINTS}
          onFind={props.onFind ?? null}
        />
      )}
      {props.mine !== null && first?.teamId === props.mine && (
        <SendRow
          analysis={analysis}
          offers={props.offers}
          go={props.go}
          worse={costly || (judged && toneFor(first.value) === "down")}
        />
      )}
    </>
  );
}

function Trust(props: {
  readonly analysis: TradeAnalysisOut;
  readonly judged: boolean;
  readonly espn: boolean;
}): JSX.Element {
  const { analysis, judged } = props;
  return (
    <More label="How far to trust this">
      <p class="otl-note">
        Estimate, not a promise, and not advice on whether to accept. Each team's number is the
        change in its best starting lineup's projected points over weeks {analysis.week} to{" "}
        {analysis.week + analysis.weeksCounted - 1}. The lineup counts players missing games as
        often as their projections say and fills open spots with pickups, so a player who would not
        start for a team adds nothing to it. Playoff odds are not shown. The points shown are marked
        down, because past trades brought less than the projections said.
        {analysis.byesKnown && " Byes are in the numbers (from the season's schedule)."}
      </p>
      {judged && (
        <p class="otl-note">
          How far to trust it: on 8,116 real Sleeper trades from 2022 to 2025 with a clear winner,
          that weren't used to choose it, this number named the side that gained more 60% of the
          time. It's far from a sure call: injuries and the managers' later moves change a lot.
          {props.espn ? " Not tested on ESPN leagues." : ""}
        </p>
      )}
    </More>
  );
}

/** The traded players the number can't count (individual defenders), and whether anyone
 * rated changes hands. Half of such a trade isn't counted: nothing is said about who wins. */
function leftOut(analysis: TradeAnalysisOut) {
  const gets = analysis.sides.flatMap((s) => s.gets);
  return {
    unrated: gets.filter((p) => p.unrated === true).map((p) => p.name),
    counted: gets.some((p) => p.unrated !== true),
  };
}

export function toneFor(value: number): Tone {
  return Math.abs(value) < EVEN_POINTS ? "flat" : value > 0 ? "up" : "down";
}

/** The trade in two or three words for the person. */
export function verdictWords(value: number): string {
  const tone = toneFor(value);
  return tone === "flat"
    ? "About even for you"
    : tone === "up"
      ? "Better for you"
      : "Worse for you";
}

/** The time a gain covers, said the same way on every page (#1473). */
function timeWords(weeks: number): string {
  return weeks === 1 ? "this week" : `next ${weeks} weeks`;
}

/** A side's change: points a week large, as on a trade idea, and the whole stretch small
 * under it. */
export function Change(props: { readonly total: number; readonly weeks: number }): JSX.Element {
  const { total, weeks } = props;
  return (
    // Drawn anew when it changes, so the change is seen.
    <span class="otl-change" key={total}>
      <Figure tone={toneFor(total)} under="a week">
        {signed(total / Math.max(weeks, 1))}
      </Figure>
      {weeks > 1 && (
        <span class="otl-change-total">
          {signed(total)}, {timeWords(weeks)}
        </span>
      )}
    </span>
  );
}

/** The answer in one glance, when the person's own team is in the trade. It names what
 * the number counts and never suggests it adds up from the players' numbers. */
function Verdict(props: {
  readonly analysis: TradeAnalysisOut;
  readonly you: string | null;
}): JSX.Element | null {
  const { weeksCounted } = props.analysis;
  const side = props.analysis.sides.find((s) => s.teamId === props.you);
  if (side === undefined) return null;
  return (
    <div class="otl-verdict">
      <div class="otl-side-words">
        <strong>{verdictWords(side.value)}</strong>
        <span class="otl-team-sub">Change in your best lineup's projected points</span>
      </div>
      <Change total={side.value} weeks={weeksCounted} />
    </div>
  );
}

/** Below this, real trades went the number's way little more often than a coin. */
const COIN_FLIP = 0.55;

/** How sure to be: how often real trades like this one went the way the number says. With
 * `you` (the person's team, when it is in the trade) the side ahead is named, so the odds
 * are not read as theirs when both teams gain. */
export function confidenceLine(analysis: TradeAnalysisOut, you: string | null = null): string {
  const { confidence } = analysis;
  const percent = `${Math.round(confidence.rate * 100)}%`;
  if (confidence.rate < COIN_FLIP) {
    return `Close to even. Real trades this close went the way the number said only ${percent} of the time: about a coin flip.`;
  }
  const ahead = analysis.sides.find((side) => side.teamId === confidence.favoured);
  if (analysis.sides.some((side) => side.teamId === you)) {
    const who = you === confidence.favoured ? "you" : (ahead?.label ?? "the other team");
    return `In past trades this lopsided, the side ahead (here ${who}) came out ahead ${percent} of the time.`;
  }
  return `${ahead?.label ?? "One side"} is ahead by ${confidence.gap.toFixed(0)} points on this number, ${timeWords(analysis.weeksCounted)}. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead ${percent} of the time.`;
}

function SideView(props: {
  readonly side: TradeSideOut;
  readonly weeksCounted: number;
  /** This side is the person's own team. */
  readonly you: boolean;
  /** `null`: the trade is judged. Else the players its number leaves out, or "" when no
   * number is shown because nobody rated changes hands. */
  readonly without: string | null;
}): JSX.Element {
  const { side, without } = props;
  return (
    <div class="otl-trade-side">
      <div class="otl-half-team ot-taps">
        <TeamTap team={teamNumber(side.teamId)} name={side.label} mine={props.you} />
        <h3>{props.you ? `${side.label} (you)` : side.label}</h3>
        {/* The person's own numbers stand once, in the answer above. */}
        {without === null && !props.you && <Change total={side.value} weeks={props.weeksCounted} />}
      </div>
      {without !== null && without !== "" && (
        <div class="otl-without">
          <span class="otl-team-sub">Without {without}</span>
          <Figure tone="flat" under="pts">
            {signed(side.value)}
          </Figure>
        </div>
      )}
      <div>
        <h4>{props.you ? "You get" : "Gets"}</h4>
        <Faces players={side.gets} />
      </div>
      {side.dropped.length > 0 && (
        <p class="otl-team-sub">
          Has to drop {withNames(names(side.dropped, ", "), side.dropped)} to fit the roster.
        </p>
      )}
      {without === null && (side.starts.length > 0 || side.weekly.length > 0) && (
        <More label="Lineup changes and each week">
          <div class="otl-side-detail">
            <Starts side={side} weeks={props.weeksCounted} />
            <Weekly side={side} />
          </div>
        </More>
      )}
    </div>
  );
}

/** Who starts more and who starts less in the team's best lineup, out of the weeks counted. */
function Starts(props: {
  readonly side: TradeSideOut;
  readonly weeks: number;
}): JSX.Element | null {
  const { side, weeks } = props;
  const more = side.starts.filter((s) => s.after > s.before);
  const less = side.starts.filter((s) => s.after < s.before);
  if (more.length === 0 && less.length === 0) return null;
  const of = (share: number): number => Math.round(share * weeks);
  const list = (title: string, rows: readonly StartOut[]): JSX.Element | null =>
    rows.length === 0 ? null : (
      <div>
        <h4>{title}</h4>
        <ul class="otl-tfaces">
          {rows.map((s) => (
            <li key={s.player.playerId} class="ot-taps">
              <Tap player={s.player} size="s" />
              <span class="otl-tface-words">
                <strong>{s.player.name}</strong>{" "}
                <span class="otl-team-sub">
                  {of(s.after)} of {weeks} weeks, was {of(s.before)}
                </span>
              </span>
            </li>
          ))}
        </ul>
      </div>
    );
  return (
    <>
      {list("Starts more", more)}
      {list("Starts less", less)}
    </>
  );
}

/** The lineup change in each week counted, as a small bar per week with its number, so
 * the bars need no other text alternative. A week in which a traded player is on bye says so. */
function Weekly(props: { readonly side: TradeSideOut }): JSX.Element | null {
  const { weekly } = props.side;
  if (weekly.length === 0) return null;
  const biggest = Math.max(0.1, ...weekly.map((w) => Math.abs(w.change)));
  return (
    <div>
      <h4>Change each week</h4>
      <ol class="otl-weeks">
        {weekly.map((w) => (
          <li key={w.week}>
            <span class="otl-wk">Week {w.week}</span>
            <span class="otl-week-bar" aria-hidden="true">
              <span
                class={w.change >= 0 ? "otl-week-up" : "otl-week-down"}
                style={{ width: `${Math.round((Math.abs(w.change) / biggest) * 100)}%` }}
              />
            </span>
            <span class="otl-wk-n">{signed(w.change)}</span>
            {w.bye.length > 0 && <span class="otl-wk-bye"> bye: {w.bye.join(" and ")}</span>}
          </li>
        ))}
      </ol>
    </div>
  );
}
