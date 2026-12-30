/**
 * What is done and what is left before the draft. On the prep pages it is a tag in the
 * league's row ("5 to do") that opens the list under it; on the Draft page, one line. A
 * league that was only typed has no date, read or sheet to check, so nothing shows.
 */
import type { JSX } from "preact";

import type { Readings } from "./draft-reading";
import { Icon } from "./Icon";
import { READY_HREF } from "./links-to";
import type { LeagueSetup } from "./league-setup";
import {
  isOpen,
  isTime,
  leagueKey,
  printedOf,
  readyList,
  type Fix,
  type Item,
  type Ready,
  type ReadyStore,
} from "./ready";

export interface GetReadyProps {
  readonly setup: LeagueSetup;
  readonly ready: ReadyStore;
  /** The time now (epoch ms); tests pass their own. */
  readonly now?: number;
  /** The reader's time zone; the browser's own by default. */
  readonly timeZone?: string;
  /** The Draft page's line: the league's name, when the person has several. */
  readonly name?: string;
  /** When draft rooms were last read, once the server has answered. */
  readonly readings?: Readings | undefined;
}

const MARKS = { done: "check", todo: "circle", warn: "triangle-alert", note: "clock" } as const;
const MARK_WORDS = { done: "Done", todo: "To do", warn: "Needs a look", note: "Note" } as const;

function Row(props: { readonly item: Item; readonly onFix: (at: Fix) => void }): JSX.Element {
  const { item } = props;
  const { fix } = item;
  return (
    <li class={`ots-ready-${item.mark}`}>
      <span class="ots-ready-mark" aria-hidden="true">
        <Icon name={MARKS[item.mark]} size={item.mark === "todo" ? 16 : 18} />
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
        {fix === undefined ? null : (
          <>
            {" "}
            <button type="button" class="ots-ready-fix" onClick={() => props.onFix(fix.at)}>
              {fix.label}
            </button>
          </>
        )}
      </span>
    </li>
  );
}

/** What the server said: the last room read for the league's platform, and My list. */
function saidOf({ setup, readings }: GetReadyProps) {
  if (readings === undefined) return {};
  const { listed } = readings;
  const planned = setup.auction ? readings.plannedSpots : readings.planned;
  // We can't read a Yahoo draft room, so none is asked for.
  const room =
    setup.source.kind === "yahoo"
      ? undefined
      : readings[setup.source.kind === "sleeper" ? "sleeper" : "espn"];
  return {
    ...(room === undefined ? {} : { room }),
    ...(listed === undefined ? {} : { listed }),
    ...(planned === undefined ? {} : { planned }),
  };
}

/** The league's printed sheet and finished practice: the newer of this browser's and the
 * account's (#2979). */
function marksOf({ ready, readings }: GetReadyProps, key: string) {
  const here = { printed: ready.printed[key], practicedAt: ready.practiced[key] };
  const kept = readings?.done;
  if (kept === undefined || kept.league !== key) return here;
  const sheet = printedOf(kept.printed);
  const practiced = isTime(kept.practicedAt) ? kept.practicedAt : 0;
  return {
    printed: sheet !== null && sheet.at > (here.printed?.at ?? 0) ? sheet : here.printed,
    practicedAt: practiced > (here.practicedAt ?? 0) ? practiced : here.practicedAt,
  };
}

/** The list for the league in `setup`, or null when there is none to show: settings that
 * were only typed, or a league that has drafted. */
export function readyFor(props: GetReadyProps): Ready | null {
  const { setup, ready } = props;
  const key = leagueKey(setup.source);
  if (key === null) return null;
  const list = readyList({
    setup,
    facts: ready.facts[key],
    shape: ready.shapes[key],
    ...marksOf(props, key),
    now: props.now ?? Date.now(),
    ...saidOf(props),
    ...(props.timeZone === undefined ? {} : { timeZone: props.timeZone }),
  });
  return list.show ? list : null;
}

export const leftOf = (items: readonly Item[]): number => items.filter(isOpen).length;

/** "5 to do" in the league's row: opens the list under it. */
export function ReadyTag(props: {
  readonly left: number;
  readonly open: boolean;
  readonly onToggle: () => void;
}): JSX.Element {
  const { left } = props;
  return (
    <button
      type="button"
      class="ots-todo"
      data-left={left > 0}
      aria-expanded={props.open}
      onClick={props.onToggle}
    >
      <span>{left === 0 ? "All set" : `${left} to do`}</span>
    </button>
  );
}

const WEEK = 7 * 86_400_000;

/** In the week before a snake draft on ESPN or Sleeper, the page for someone who will be
 * away is offered (#2976). Not a thing to tick. */
export function awayOffered(props: GetReadyProps): boolean {
  const { setup, ready } = props;
  const key = leagueKey(setup.source);
  if (key === null || setup.auction || setup.source.kind === "yahoo") return false;
  const facts = ready.facts[key];
  const date = facts?.dateMs ?? null;
  if (date === null || facts?.drafted === true) return false;
  const left = date - (props.now ?? Date.now());
  return left >= 0 && left <= WEEK;
}

/** The list itself: the draft date, each thing done or to do, and what draft night takes. */
export function ReadyItems(props: {
  readonly platform: "espn" | "sleeper" | "yahoo";
  /** The draft date line; null after the draft, when only the settings are left. */
  readonly date: string | null;
  readonly items: readonly Item[];
  readonly onFix: (at: Fix) => void;
  /** The line for someone who can't make the draft ({@link awayOffered}). */
  readonly away?: boolean;
}): JSX.Element {
  const { date } = props;
  return (
    <>
      {date === null || date === "" ? null : (
        <p class="ots-ready-date">
          <strong>Get ready</strong> <span>{date}</span>
        </p>
      )}
      <ul>
        {props.items.map((item) => (
          <Row key={item.text} item={item} onFix={props.onFix} />
        ))}
      </ul>
      {props.away === true && (
        <p class="ots-league-note">
          Can't make it? <a href="/app/away/">Set up your draft beforehand</a>
        </p>
      )}
      {date === null || props.platform === "yahoo" ? null : (
        <p class="ots-league-note">
          {props.platform === "espn"
            ? "On draft night, open the ESPN draft room on your computer. The panel appears by itself."
            : "On draft night, open the Draft page and press Open the draft."}
        </p>
      )}
    </>
  );
}

/** One line for the Draft page, where people land: how much is left, linking to the list on
 * the Prep board. Nothing for a league that was only typed, or one that has drafted. */
export function GetReadyLine(props: GetReadyProps): JSX.Element | null {
  const list = readyFor(props);
  if (list === null) return null;
  const left = leftOf(list.items);
  const whose = props.name === undefined ? "" : `${props.name}: `;
  // Nothing was read of this league here yet: counting what's "left" would be a guess.
  if (!list.checked) {
    return (
      <p class="ots-ready-line">
        <a href={READY_HREF}>
          {props.name === undefined
            ? "Get ready for your draft"
            : `Get ready for ${props.name}'s draft`}
        </a>
        {" · open the Board to check your league"}
      </p>
    );
  }
  const note = list.items.find((item) => item.mark === "note");
  return (
    <>
      <p class="ots-ready-line">
        <a href={READY_HREF}>
          {whose}Get ready:{" "}
          {list.done ? "all set" : left === 1 ? "1 thing left" : `${left} things left`}
        </a>
        {list.date === "" ? "" : ` · ${list.date}`}
      </p>
      {note === undefined ? null : <p class="ots-ready-line">{note.text}</p>}
    </>
  );
}
