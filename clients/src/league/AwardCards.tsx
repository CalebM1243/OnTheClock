/** The Season recap's awards as cards: yours in one, everyone else's in a grid. */
import type { JSX } from "preact";

import { withNames } from "../player/Tap";
import { TeamDisc } from "../site/TeamDisc";
import type { Award, RecapInput } from "./recap-text";
import { Figure } from "./TeamRow";

const YOU = " (you)";

/** The awards with "(you)" on the person's own team. */
export function marked(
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
export function AwardCard(props: { readonly award: Award; readonly lead?: boolean }): JSX.Element {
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

/** What the person's own team won, ahead of everyone else's. `bare`: under a card that has
 * named the team already. */
export function YourAwards(props: {
  readonly awards: readonly Award[];
  readonly bare?: boolean;
}): JSX.Element {
  const { awards, bare = false } = props;
  const [first] = awards;
  const name = first?.mine ?? "";
  const won = awards.some((a) => a.id !== "your-season");
  return (
    <section class="ots-card otl-leadcard otr-yours" aria-labelledby="otr-yours-title">
      <div class="otl-half-team">
        {!bare && first?.team !== undefined && (
          <TeamDisc team={first.team} name={name} mine size="l" />
        )}
        <span class="otl-team-words">
          {!bare && <span class="otl-kicker">{name}</span>}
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

/** Everyone else's awards, two or three across where there is room. */
export function AwardGrid(props: { readonly awards: readonly Award[] }): JSX.Element | null {
  if (props.awards.length === 0) return null;
  return (
    <ul class="otr-grid">
      {props.awards.map((a) => (
        <li key={a.id} class="ots-card otr-award">
          <AwardCard award={a} />
        </li>
      ))}
    </ul>
  );
}

export function HindsightNote(): JSX.Element {
  return (
    <p class="otl-note">
      Hindsight: every award looks back at weeks already played. Trade and pickup awards use the
      grades on the Trades and pickups page. Bench points and luck count the regular season only.
    </p>
  );
}
