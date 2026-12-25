/**
 * The answer under "Check a trade": first what the trade does for the person, as one big
 * number, then how often such trades went that way, then each team's own change. How the
 * numbers are made is folded at the end.
 */
import type { JSX } from "preact";
import { useEffect, useRef } from "preact/hooks";

import type { StartOut, TradeAnalysisOut, TradeSideOut } from "../core/api.gen";
import { listed, unratedWords } from "../core/idp";
import { TeamDisc } from "../site/TeamDisc";
import { More } from "./More";
import { Pic } from "./pics";
import { plural } from "./plural";
import { Figure, type Tone } from "./TeamRow";
import { signed, type LoadedTrade } from "./trade-load";
import { MarkButtons, type OffersState } from "./TradeOffers";
import { Faces, names, teamNumber } from "./TradePieces";

export function Result(props: {
  readonly result: LoadedTrade;
  readonly offers: OffersState;
  /** The person's own team when it is the first side of this trade. */
  readonly mine: string | null;
  /** The person's own team, whichever side it is on (null: not known). */
  readonly you: string | null;
}): JSX.Element {
  const { result } = props;
  // The answer is below the two sides: bring it into view.
  const shown = useRef<HTMLElement>(null);
  useEffect(() => {
    shown.current?.scrollIntoView?.({ block: "nearest" });
  }, [result]);
  if (result.kind !== "ok") {
    return (
      <p class="otd-problem" role="alert">
        {result.kind === "needs-key"
          ? "Enter your access key on the Waivers tab first."
          : result.message}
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
      aria-live="polite"
    >
      <h2 id="otl-trade-result">{judged ? "What this trade changes" : "Not judged"}</h2>
      {judged ? (
        <>
          <Verdict analysis={analysis} you={you} />
          <p class="otl-trade-confidence">{confidenceLine(analysis, you)}</p>
        </>
      ) : (
        <p>{unratedWords(unrated)}</p>
      )}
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
      <AnalyzedMarks analysis={analysis} offers={props.offers} mine={props.mine} />
      {!analysis.byesKnown && counted && (
        <p class="otl-note">
          Byes are missing from the numbers: the season's schedule couldn't be read, so at most next
          week's bye is known.
        </p>
      )}
      <More label="How far to trust this">
        <p class="otl-note">
          Estimate, not a promise, and not advice on whether to accept. Each team's number is the
          change in its best starting lineup's projected points over weeks {analysis.week} to{" "}
          {analysis.week + analysis.weeksCounted - 1}. The lineup counts players missing games as
          often as their projections say and fills open spots from the waiver wire, so a player who
          would not start for a team adds nothing to it. Playoff odds are not shown. The points
          shown are scaled to what the lineup gap really brought on past trades.
          {analysis.byesKnown && " Byes are in the numbers (from the season's schedule)."}
        </p>
        {judged && (
          <p class="otl-note">
            How far to trust it: on 8,116 real Sleeper trades from 2022 to 2025 with a clear winner,
            that weren't used to choose it, this number named the side that gained more 60% of the
            time. It's far from a sure call: injuries and the managers' later moves change a lot.
          </p>
        )}
      </More>
    </section>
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

/** Below this many points the trade is about even for the person. */
const EVEN_POINTS = 0.5;

function toneFor(value: number): Tone {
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

/** " (+2.1 a week)", or nothing when a week rounds to 0.0 (a small total over many weeks). */
export function perWeekText(value: number, weeksCounted: number): string {
  const each = (Math.abs(value) / Math.max(weeksCounted, 1)).toFixed(1);
  return weeksCounted <= 1 || Number(each) === 0 ? "" : ` (${value > 0 ? "+" : "-"}${each} a week)`;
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
        <span class="otl-team-sub">
          Change in your best lineup's projected points over {plural(weeksCounted, "week")}
          {perWeekText(side.value, weeksCounted)}
        </span>
      </div>
      <Figure tone={toneFor(side.value)} under="pts">
        {signed(side.value)}
      </Figure>
    </div>
  );
}

/** "I offered this" for a trade analyzed here, when it is the person's team giving. */
function AnalyzedMarks(props: {
  readonly analysis: TradeAnalysisOut;
  readonly offers: OffersState;
  readonly mine: string | null;
}): JSX.Element | null {
  const { analysis, mine } = props;
  const [you, them] = analysis.sides;
  if (you === undefined || them === undefined || you.teamId !== mine) return null;
  const weeks = Math.max(analysis.weeksCounted, 1);
  return (
    <MarkButtons
      state={props.offers}
      what={`${names(you.gives, ", ")} for ${names(you.gets, ", ")}`}
      entry={{
        teamId: them.teamId,
        label: them.label,
        gives: you.gives.map((p) => p.playerId),
        gets: you.gets.map((p) => p.playerId),
        week: analysis.week,
        yourWeekly: Math.round((you.value / weeks) * 10) / 10,
        theirWeekly: Math.round((them.value / weeks) * 10) / 10,
      }}
    />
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
  return `${ahead?.label ?? "One side"} is ahead by ${confidence.gap.toFixed(0)} points on this number, over ${plural(analysis.weeksCounted, "week")}. In real trades this lopsided, with about as many weeks left and players moving, the side ahead came out ahead ${percent} of the time.`;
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
      <div class="otl-half-team">
        <TeamDisc team={teamNumber(side.teamId)} name={side.label} mine={props.you} />
        <h3>{props.you ? `${side.label} (you)` : side.label}</h3>
        {without === null && (
          <Figure tone={toneFor(side.value)} under="pts">
            {signed(side.value)}
          </Figure>
        )}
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
        <p class="otl-team-sub">Has to drop {names(side.dropped, ", ")} to fit the roster.</p>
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
            <li key={s.player.playerId}>
              <Pic player={s.player} size="s" />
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
