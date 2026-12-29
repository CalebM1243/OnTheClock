/**
 * "What stands out" (#2539): up to three facts about him, each with the page it comes
 * from. The server picks them; this only says them. Facts, never advice.
 */
import type { JSX } from "preact";

import type { AheadFact, RoleFact, TouchdownsFact } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { DEFENSES_GIVE, PLAYING_TIME, TOUCHDOWN_LUCK } from "../site/links-to";

export type StandOut = TouchdownsFact | RoleFact | AheadFact;

// Here, not with the sheet's styles: most players have nothing to say.
const CSS = `
.otv .otv-stands h3 { font-family: var(--ot-font-head); font-size: var(--ot-text-lg); font-weight: 700; line-height: 1.3; }
.otv .otv-stands ul { margin: var(--ot-space-1) 0 0; padding: 0; list-style: none; }
.otv-stands li { display: flex; gap: var(--ot-space-2); padding: var(--ot-space-2) 0; border-top: 1px solid var(--ot-line); font-size: var(--ot-text-base); line-height: 1.45; }
.otv-stands li[data-down="true"] > svg { transform: scaleY(-1); }
.otv-stands li > svg { flex: none; margin-top: 3px; color: var(--ot-muted); }
.otv .otv-stands .otv-credit { color: var(--ot-muted); font-size: var(--ot-text-xs); }
`;

const PEOPLE: Readonly<Record<string, string>> = {
  QB: "quarterbacks",
  RB: "running backs",
  WR: "receivers",
  TE: "tight ends",
};
const COUNT = ["no", "one", "two", "three"];

function touchdownWords(fact: TouchdownsFact): string {
  const about = Math.round(fact.expected);
  if (fact.thrown) {
    return `Threw ${fact.scored} touchdowns on chances worth about ${about}.`;
  }
  const scored = fact.scored === 1 ? "1 touchdown" : `${fact.scored} touchdowns`;
  return `${scored} on chances worth about ${about}.`;
}

function roleWords(fact: RoleFact): string | null {
  if (fact.by === "snaps") {
    return `On the field for ${fact.snapsNow}% of plays in the last two games, ${fact.snapsBefore}% before.`;
  }
  const sum = (a: number | null, b: number | null): number | null =>
    a === null || b === null ? null : Math.round((a + b) * 10) / 10;
  const now = sum(fact.targetsNow, fact.carriesNow);
  const before = sum(fact.targetsBefore, fact.carriesBefore);
  if (now === null || before === null) return null;
  return `${now} targets and carries a game in the last two, ${before} before.`;
}

function aheadWords(fact: AheadFact, people: string): string {
  const end = `among the ten that give up the ${fact.way} to ${people}.`;
  if (fact.of === 1) return `His next opponent is ${end}`;
  if (fact.count === fact.of) {
    return fact.of === 2
      ? `Both of his next two opponents are ${end}`
      : `His next three opponents are all ${end}`;
  }
  const count = COUNT[fact.count] ?? String(fact.count);
  return `${count.charAt(0).toUpperCase()}${count.slice(1)} of his next ${COUNT[fact.of]} opponents are ${end}`;
}

interface Row {
  readonly icon: "trophy" | "trending-up" | "swords";
  readonly words: string;
  readonly href: string;
  readonly page: string;
  /** He has less to do than before: the arrow points down. */
  readonly down?: boolean;
}

function rowOf(fact: StandOut, people: string): Row | null {
  if (fact.kind === "touchdowns") {
    return {
      icon: "trophy",
      words: touchdownWords(fact),
      href: TOUCHDOWN_LUCK,
      page: "Touchdown luck",
    };
  }
  if (fact.kind === "role") {
    const words = roleWords(fact);
    return words === null
      ? null
      : {
          icon: "trending-up",
          words,
          href: PLAYING_TIME,
          page: "Playing time",
          down: fact.way === "down",
        };
  }
  return {
    icon: "swords",
    words: aheadWords(fact, people),
    href: DEFENSES_GIVE,
    page: "What defenses give up",
  };
}

export function StandsOut(props: {
  readonly facts: readonly StandOut[];
  readonly position: string;
  /** Opens "What defenses give up" where the sheet is already on League. */
  readonly onDefenses?: (() => void) | undefined;
}): JSX.Element | null {
  const people = PEOPLE[props.position] ?? "his position";
  const rows = props.facts.flatMap((fact) => rowOf(fact, people) ?? []);
  if (rows.length === 0) return null;
  const open = (event: Event): void => {
    if (props.onDefenses === undefined) return;
    event.preventDefault();
    props.onDefenses();
  };
  return (
    <section class="otv-stands" aria-label="What stands out">
      <style>{CSS}</style>
      <h3>What stands out</h3>
      <ul>
        {rows.map((row) => (
          <li key={row.page} data-down={row.down}>
            <Icon name={row.icon} />
            <span>
              {row.words}{" "}
              <a
                class="ots-asked"
                href={row.href}
                onClick={row.href === DEFENSES_GIVE ? open : undefined}
              >
                {row.page}
              </a>
            </span>
          </li>
        ))}
      </ul>
      {props.facts.some((fact) => fact.kind === "touchdowns") && (
        <p class="otv-credit">
          Expected touchdowns by{" "}
          <a class="ots-asked" href="https://github.com/ffverse/ffopportunity">
            ffopportunity
          </a>{" "}
          (ffverse), from nflverse play data, under{" "}
          <a class="ots-asked" href="https://creativecommons.org/licenses/by-sa/4.0/">
            CC BY-SA 4.0
          </a>
          .
        </p>
      )}
    </section>
  );
}
