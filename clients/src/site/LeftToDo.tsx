/**
 * What is left before the draft, as rows on the Draft page: the first few things from the
 * "Get ready" list, each leading to where it is done, and the way to the whole list. It loads
 * after the page is up (LeftToDoLater), so the page a person lands on is no heavier for it.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { useComeBack } from "./come-back";
import type { Readings } from "./draft-reading";
import { readyFor } from "./GetReady";
import { Icon, type IconName } from "./Icon";
import { cleanSetup, loadSetup, type LeagueSetup } from "./league-setup";
import { LEFT_CSS } from "./left-to-do.styles";
import { READY_HREF } from "./links-to";
import { isOpen, leagueKey, loadReady, type Item } from "./ready";
import { keptSetups } from "./setups";

/** For a page that loads this part by itself and has no other use for the reading. */
export { readDraftReadings } from "./draft-reading";

const MOST = 3;
const MARKS = { done: "check", todo: "circle", warn: "triangle-alert" } as const;

export interface LeftToDoProps {
  readonly storage: TextStore;
  /** The league the page is about (`sleeper:123`). */
  readonly league: string;
  /** The person's draft spot as the page just read it. A league saved before its order was set
   * still says there is none, right under a card that names the spot. */
  readonly spot?: number | null | undefined;
  /** Asks when draft rooms were last read on this account; without it that is left out. */
  readonly read?: (() => Promise<Readings | undefined>) | undefined;
  /** Makes `league` the one the Board shows, then opens the Board. */
  readonly onBoard: () => void;
  /** Rows under the list that have nothing to tick: a way somewhere, or one thing to know. */
  readonly also?: readonly Also[] | undefined;
  /** A row above the list: what comes before anything in it (a keeper league's keepers). */
  readonly first?: Also;
  /** A second list on one page (another draft's card): whose it is, to tell them apart. */
  readonly of?: string;
  /** The time now (epoch ms); tests pass their own. */
  readonly now?: number | undefined;
}

export interface Also {
  readonly icon: IconName;
  readonly name: string;
  readonly text: string;
  readonly href?: string;
}

/** What to do about an item, for its row: the Board's list says how things stand ("No finished
 * practice draft yet") beside a button; here the row is the button. */
function taskOf(item: Item): string {
  if (item.task !== undefined) return item.task;
  if (item.link?.href === "/app/practice/") return "Practice this draft";
  if (item.link?.href === "/app/cheatsheet/") {
    return item.mark === "warn" ? "Print your cheat sheet again" : "Print your cheat sheet";
  }
  if (item.link !== undefined) return "Test the draft room in a mock draft";
  if (item.fix?.at === "scoring") return "Check your league's scoring";
  return item.fix === undefined ? "Open this league on ESPN" : "Read your league again";
}

/** The Board's own words, where they say more than the row does. */
const saysMore = (item: Item): boolean =>
  item.mark === "warn" ||
  item.optional === true ||
  item.link?.href.startsWith("/app/guide/") === true ||
  !item.link;

function Row(props: { readonly item: Item }): JSX.Element {
  const { item } = props;
  const { mark, text, link } = item;
  if (mark === "done" || mark === "note") {
    return (
      <li data-mark={mark}>
        {mark === "done" ? (
          <span class="otd-mark">
            <Icon name={MARKS.done} size={18} />
          </span>
        ) : null}
        {mark === "done" ? text : <small>{text}</small>}
      </li>
    );
  }
  return (
    <li data-mark={mark}>
      <span class="otd-mark">
        <Icon name={MARKS[mark]} size={18} />
      </span>
      <a href={link?.href ?? READY_HREF}>
        {taskOf(item)}
        {saysMore(item) ? <small>{text}</small> : null}
      </a>
      <Icon name="chevron-right" />
    </li>
  );
}

/** What is done, out of the way until asked for. */
function Done({ items }: { readonly items: readonly Item[] }): JSX.Element | null {
  if (items.length === 0) return null;
  return (
    <details class="otd-done-list">
      <summary>{items.length} done</summary>
      <ul>
        {items.map((item) => (
          <li key={item.text}>
            <s>{item.text}</s>
          </li>
        ))}
      </ul>
    </details>
  );
}

function AlsoRow(props: { readonly row: Also }): JSX.Element {
  const { row } = props;
  const id = `otd-also-${row.icon}`;
  // The link is the name alone, so it is called what it shows; its ::after covers the row.
  return (
    <li data-also>
      <span class="otd-mark">
        <Icon name={row.icon} size={18} />
      </span>
      <span class="otd-also">
        {row.href === undefined ? (
          row.name
        ) : (
          <a href={row.href} aria-describedby={id}>
            {row.name}
          </a>
        )}
        <small id={id}>{row.text}</small>
      </span>
      {row.href === undefined ? null : <Icon name="chevron-right" />}
    </li>
  );
}

/** `league`'s preparation (the one in use, or what was kept for it), with the spot the page
 * just read where none was saved. */
function setupNow({ storage, spot, league }: LeftToDoProps): LeagueSetup {
  const active = loadSetup(storage);
  const kept =
    leagueKey(active.source) === league
      ? undefined
      : keptSetups(storage).find((one) => leagueKey(cleanSetup(one.setup).source) === league);
  const saved = kept === undefined ? active : cleanSetup(kept.setup);
  return saved.slot === 0 && spot ? { ...saved, slot: spot } : saved;
}

/** How many things are left for a league's draft, or null where nothing was read of it. */
export function leftFor(
  props: Pick<LeftToDoProps, "storage" | "league"> & {
    readonly readings?: Readings | undefined;
  },
): number | null {
  const setup = setupNow({ ...props, onBoard: () => undefined });
  if (leagueKey(setup.source) !== props.league) return null;
  const ready = readyFor({ setup, ready: loadReady(props.storage), readings: props.readings });
  return ready === null || !ready.checked ? null : ready.items.filter(isOpen).length;
}

/** The rows to show of a list: how many things are left, the first of what is open (and
 * whatever the page needs saying once), and what is done. */
function shown(items: readonly Item[]) {
  const count = items.filter(isOpen).length;
  // What is worth making (it has a `task`) comes after what is counted, and says it is
  // optional: mixed in, "3 things left" stood over five open circles.
  const first = [
    ...items.filter(isOpen).slice(0, MOST),
    ...items.filter((item) => item.task !== undefined),
  ];
  const all: readonly Item[] =
    count === 0 ? [{ mark: "done", text: "You're all set for draft night" }, ...first] : first;
  const notes = items.filter((item) => item.mark === "note");
  return {
    count,
    rows: [...all, ...notes],
    done: items.filter((item) => item.mark === "done"),
  };
}

const titleId = ({ of, league }: LeftToDoProps): string =>
  of === undefined ? "otd-left-title" : `otd-left-title-${league}`;

const named = (props: LeftToDoProps) =>
  props.of === undefined
    ? { "aria-labelledby": titleId(props) }
    : { "aria-label": `Left to do for ${props.of}` };

export function LeftToDo(props: LeftToDoProps): JSX.Element | null {
  const { storage, league, read, also = [] } = props;
  const [readings, setReadings] = useState<Readings | undefined>(undefined);
  // Marks made on another page, and a draft room read meanwhile, show on coming back.
  const back = useComeBack();
  useEffect(() => {
    let live = true;
    read?.().then(
      (found) => {
        if (live) setReadings(found);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [league, back]);
  const setup = setupNow(props);
  const mine = leagueKey(setup.source) === league;
  const ready = mine
    ? readyFor({
        setup,
        ready: loadReady(storage),
        readings,
        ...(props.now === undefined ? {} : { now: props.now }),
      })
    : null;
  const above = props.first === undefined ? null : <AlsoRow row={props.first} />;
  const under = also.map((row) => <AlsoRow key={row.name} row={row} />);
  // The Board is on another league, or nothing was read of this one: a count would be a guess.
  if (ready === null || !ready.checked) {
    return (
      <section class="ots-card otd-left" {...named(props)}>
        <style>{LEFT_CSS}</style>
        <div class="otd-left-head">
          <h2 id={titleId(props)}>Before draft night</h2>
        </div>
        <ul class="otd-rows">
          {above}
          <li>
            <a
              href={READY_HREF}
              onClick={(event) => {
                event.preventDefault();
                props.onBoard();
              }}
            >
              Get ready for this draft
            </a>
            <Icon name="chevron-right" />
          </li>
          {under}
        </ul>
      </section>
    );
  }
  const { count, rows, done } = shown(ready.items);
  return (
    <section class="ots-card otd-left" {...named(props)}>
      <style>{LEFT_CSS}</style>
      <div class="otd-left-head">
        <h2 id={titleId(props)}>
          {count === 0
            ? "Before draft night"
            : `${count} ${count === 1 ? "thing" : "things"} left to do`}
        </h2>
        <a href={READY_HREF}>The whole list</a>
      </div>
      <ul class="otd-rows">
        {above}
        {rows.map((item) => (
          <Row key={item.text} item={item} />
        ))}
        {under}
      </ul>
      <Done items={done} />
    </section>
  );
}
