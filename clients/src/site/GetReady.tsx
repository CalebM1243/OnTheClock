/**
 * What is done and what is left before the draft. On the prep pages it is a tag in the
 * league's row ("5 to do") that leads to the list on the Draft page (LeftToDo.tsx). A
 * league that was only typed has no date, read or sheet to check: there the tag opens what
 * its settings lack.
 */
import type { JSX } from "preact";

import type { Readings } from "./draft-reading";
import { Icon } from "./Icon";
import { READY_HREF } from "./links-to";
import { keepersDone, kindKeyOf, kindOfSource, type KeepersDone, type Kind } from "./league-kind";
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
  /** What kind of league it is and what is known of its keepers ({@link leagueSays}). */
  readonly kind?: Kind | undefined;
  readonly keepers?: KeepersDone | undefined;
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

/** What this browser was told of a league's kind and keepers, for the list. */
export function leagueSays(
  storage: Parameters<typeof keepersDone>[0],
  source: LeagueSetup["source"],
): Pick<GetReadyProps, "kind" | "keepers"> {
  const key = kindKeyOf(source);
  if (key === null) return {};
  return { kind: kindOfSource(storage, source), keepers: keepersDone(storage, key) };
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
    shape: { ...ready.shapes[key], kind: props.kind },
    keepers: props.keepers,
    ...marksOf(props, key),
    now: props.now ?? Date.now(),
    ...saidOf(props),
    ...(props.timeZone === undefined ? {} : { timeZone: props.timeZone }),
  });
  return list.show ? list : null;
}

export const leftOf = (items: readonly Item[]): number => items.filter(isOpen).length;

const tagWords = (left: number): string => (left === 0 ? "All set" : `${left} to do`);

/** "5 to do" in the league's row: opens what is under it. */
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
      <span>{tagWords(left)}</span>
    </button>
  );
}

/** The same tag before a draft: the way to the list on the Draft page, its one home. */
export function ReadyLink({ left }: { readonly left: number }): JSX.Element {
  return (
    <a class="ots-todo" data-left={left > 0} href={READY_HREF}>
      <span>{tagWords(left)}</span>
    </a>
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

/** What the settings themselves lack, under the tag: a league with no draft ahead, or
 * settings that were typed. The list before a draft is on the Draft page (LeftToDo.tsx). */
export function ReadyItems(props: {
  readonly items: readonly Item[];
  readonly onFix: (at: Fix) => void;
}): JSX.Element {
  return (
    <ul>
      {props.items.map((item) => (
        <Row key={item.text} item={item} onFix={props.onFix} />
      ))}
    </ul>
  );
}
