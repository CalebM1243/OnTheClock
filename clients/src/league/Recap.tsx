/**
 * The season recap: league awards as cards that screenshot well. Sharing is
 * copy-only (text or a screenshot you take): there is no public link.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { SeasonCardsLink } from "../season/SeasonCardsLink";
import { ShareSeason } from "../share/ShareSeason";
import { TeamDisc } from "../site/TeamDisc";
import { Figure } from "./TeamRow";
import { seasonResult } from "./season-result";
import { withNames } from "../player/Tap";
import { buildAwards, recapText, type Award, type RecapInput } from "./recap-text";

const YOU = " (you)";

/** The awards with "(you)" on the person's own team. */
function marked(
  awards: readonly Award[],
  input: RecapInput,
  you: number | null | undefined,
): readonly Award[] {
  if (you === null || you === undefined) return awards;
  const name = input.teamName?.(you) ?? `Team ${you}`;
  return awards.map((a) => {
    if (a.team !== you) return a;
    const winner = a.winner === name ? `${name}${YOU}` : a.winner;
    return { ...a, winner, mine: a.mine ?? name };
  });
}

const toneIn = (stat: string): "up" | "down" | "flat" =>
  stat.startsWith("+") ? "up" : stat.startsWith("-") ? "down" : "flat";

function Stat(props: { readonly award: Award }): JSX.Element | null {
  const { stat, under } = props.award;
  if (stat === "") return null;
  return (
    <Figure tone={toneIn(stat)} {...(under === undefined ? {} : { under })}>
      {stat}
    </Figure>
  );
}

/** One award: whose, what for, and the number. The first leads the page in a card of its own
 * when none is the person's. */
function AwardCard(props: { readonly award: Award; readonly lead?: boolean }): JSX.Element {
  const { award: a, lead } = props;
  const inside = (
    <>
      {a.team !== undefined && (
        <TeamDisc team={a.team} name={a.winner} size={lead === true ? "l" : "m"} />
      )}
      <span class="otl-team-words">
        <span class="otl-kicker">{a.title}</span>
        <strong class="otr-winner">{a.winner}</strong>
        {a.detail !== "" && <span class="otl-team-sub">{withNames(a.detail, a.named ?? [])}</span>}
      </span>
      <Stat award={a} />
    </>
  );
  return lead === true ? <div class="ots-card otr-award otl-leadcard">{inside}</div> : inside;
}

/** What the person's own team won, ahead of everyone else's. */
function YourAwards(props: { readonly awards: readonly Award[] }): JSX.Element {
  const { awards } = props;
  const [first] = awards;
  const name = first?.mine ?? "";
  const won = awards.some((a) => a.id !== "your-season");
  return (
    <section class="ots-card otl-leadcard otr-yours" aria-labelledby="otr-yours-title">
      <div class="otl-half-team">
        {first?.team !== undefined && <TeamDisc team={first.team} name={name} mine size="l" />}
        <span class="otl-team-words">
          <span class="otl-kicker">{name}</span>
          <h3 id="otr-yours-title" class="otr-winner">
            {won ? "Your awards" : "Your season"}
          </h3>
        </span>
      </div>
      <ul class="otl-teams">
        {awards.map((a) => (
          <li key={a.id}>
            <span class="otl-team-words">
              <strong class="otl-team-name">{a.id === "your-season" ? a.winner : a.title}</strong>
              {a.detail !== "" && (
                <span class="otl-team-sub">{withNames(a.detail, a.named ?? [])}</span>
              )}
            </span>
            <Stat award={a} />
          </li>
        ))}
      </ul>
    </section>
  );
}

export function Recap(props: {
  readonly input: RecapInput;
  /** The person's own team: marked in the cards, never in the text to paste. */
  readonly you?: number | null | undefined;
  /** A season still being played isn't "the season's awards". */
  readonly heading?: string | undefined;
}): JSX.Element {
  const { input, you, heading = "The season's awards" } = props;
  const awards = buildAwards(input);
  const [said, setSaid] = useState("");
  if (awards.length === 0) {
    return <p class="ots-status">No awards yet: they appear once weeks have been played.</p>;
  }
  const all = marked(awards, input, you);
  const mine = all.filter((a) => a.mine !== undefined);
  const [lead] = all;
  const rest = mine.length > 0 ? all.filter((a) => a.mine === undefined) : all.slice(1);
  const season = you === null || you === undefined ? null : seasonResult(input, you);
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setSaid("Copying isn't available here.");
      return;
    }
    clipboard.writeText(recapText(awards)).then(
      () => setSaid("Copied the recap."),
      () => setSaid("Your browser didn't allow copying."),
    );
  };
  return (
    <section class="otl-page otr-recap" aria-labelledby="otr-title">
      <div class="otl-headline">
        <h2 id="otr-title" data-page-heading>
          {heading}
        </h2>
        <span class="otr-share">
          <span role="status">{said}</span>
          <button type="button" class="ot-btn" data-kind="primary" onClick={copy}>
            Copy as text
          </button>
          {season !== null && <ShareSeason result={season} />}
          <SeasonCardsLink input={input} you={you} />
          <a class="ot-btn" href="../record/">
            Lineup record
          </a>
        </span>
      </div>
      {mine.length > 0 ? <YourAwards awards={mine} /> : lead && <AwardCard award={lead} lead />}
      {rest.length > 0 && (
        <ul class="otr-grid">
          {rest.map((a) => (
            <li key={a.id} class="ots-card otr-award">
              <AwardCard award={a} />
            </li>
          ))}
        </ul>
      )}
      <p>
        <a class="ot-btn" href="#all-league">
          The all-league team
        </a>
      </p>
      <p class="otl-note">
        Hindsight: every award looks back at weeks already played. Trade and pickup awards use the
        grades on the Trades and pickups page. Bench points and luck count the regular season only.
      </p>
    </section>
  );
}
