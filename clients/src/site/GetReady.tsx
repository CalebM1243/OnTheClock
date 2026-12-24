/**
 * "Get ready for your draft": what is done and what is left before the draft, on the Prep
 * board under "Your league". Open while something is left; once everything is done it is
 * one line (the date and a tick) that opens to the list, so it never pushes the board down.
 * A league that was only typed has no date, read or sheet to check, so nothing shows.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { LeagueSetup } from "./league-setup";
import { leagueKey, readyList, type Item, type ReadyStore } from "./ready";

export interface GetReadyProps {
  readonly setup: LeagueSetup;
  readonly ready: ReadyStore;
  /** The time now (epoch ms); tests pass their own. */
  readonly now?: number;
  /** The reader's time zone; the browser's own by default. */
  readonly timeZone?: string;
  /** The Draft page's line: the league's name, when the person has several. */
  readonly name?: string;
}

const MARKS = { done: "✓", todo: "○", warn: "!" } as const;
const MARK_WORDS = { done: "Done", todo: "To do", warn: "Needs a look" } as const;

function Row(props: { readonly item: Item }): JSX.Element {
  const { item } = props;
  return (
    <li class={`ots-ready-${item.mark}`}>
      <span class="ots-ready-mark" aria-hidden="true">
        {MARKS[item.mark]}
      </span>
      <span class="ots-ready-text">
        <span class="ots-ready-sr">{MARK_WORDS[item.mark]}: </span>
        {item.text}
        {item.link === undefined ? null : (
          <>
            {" "}
            <a href={item.link.href}>{item.link.label}</a>
          </>
        )}
      </span>
    </li>
  );
}

export function GetReady(props: GetReadyProps): JSX.Element | null {
  const { setup, ready } = props;
  const key = leagueKey(setup.source);
  const [chosen, setChosen] = useState<boolean | null>(null);
  if (key === null) return null;
  const list = readyList({
    setup,
    facts: ready.facts[key],
    printed: ready.printed[key],
    practicedAt: ready.practiced[key],
    now: props.now ?? Date.now(),
    ...(props.timeZone === undefined ? {} : { timeZone: props.timeZone }),
  });
  if (!list.show) return null;
  // Open until everything is done, unless the person chose otherwise. On a phone it is one
  // line until something needs a look, so the page's own list is on the first screen.
  const small = globalThis.matchMedia?.("(max-width: 520px)").matches ?? false;
  const warns = list.items.some((i) => i.mark === "warn");
  const open = chosen ?? (!list.done && (!small || warns));
  const left = list.items.filter((i) => i.mark !== "done").length;
  return (
    <details class="ots-ready" open={open}>
      <summary
        onClick={(e) => {
          // The page decides: a change it made itself must not count as the person's choice.
          e.preventDefault();
          setChosen(!open);
        }}
      >
        <span class="ots-ready-head">
          <strong>Get ready</strong>
          <span>
            {list.done ? "✓ All set" : left === 1 ? "1 thing left" : `${left} things left`}
            {list.date === "" ? "" : ` · ${list.date}`}
          </span>
        </span>
      </summary>
      <ul>
        {list.items.map((item) => (
          <Row key={item.text} item={item} />
        ))}
      </ul>
      <p class="ots-league-note">
        {setup.source.kind === "espn"
          ? "On draft night, open the ESPN draft room on your computer. The panel appears by itself."
          : "On draft night, open the Draft page and press Follow your league's draft."}
      </p>
    </details>
  );
}

/** One line for the Draft page, where people land: how much is left, linking to the list on
 * the Prep board. Nothing for a league that was only typed, or one that has drafted. */
export function GetReadyLine(props: GetReadyProps): JSX.Element | null {
  const key = leagueKey(props.setup.source);
  if (key === null) return null;
  const list = readyList({
    setup: props.setup,
    facts: props.ready.facts[key],
    printed: props.ready.printed[key],
    practicedAt: props.ready.practiced[key],
    now: props.now ?? Date.now(),
    ...(props.timeZone === undefined ? {} : { timeZone: props.timeZone }),
  });
  if (!list.show) return null;
  const left = list.items.filter((i) => i.mark !== "done").length;
  const whose = props.name === undefined ? "" : `${props.name}: `;
  // Nothing was read of this league here yet: counting what's "left" would be a guess.
  if (!list.checked) {
    return (
      <p class="ots-ready-line">
        <a href="/app/board/">
          {props.name === undefined
            ? "Get ready for your draft"
            : `Get ready for ${props.name}'s draft`}
        </a>
        {" · open the Board to check your league"}
      </p>
    );
  }
  return (
    <p class="ots-ready-line">
      <a href="/app/board/">
        {whose}Get ready:{" "}
        {list.done ? "all set ✓" : left === 1 ? "1 thing left" : `${left} things left`}
      </a>
      {list.date === "" ? "" : ` · ${list.date}`}
    </p>
  );
}
