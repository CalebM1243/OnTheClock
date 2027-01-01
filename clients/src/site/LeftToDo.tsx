/**
 * What is left before the draft, as rows on the Draft page: the one "Get ready" list, each
 * row leading to where it is done. It loads after the page is up (LeftToDoLater), so the
 * page a person lands on is no heavier for it.
 */
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { useComeBack } from "./come-back";
import type { Readings } from "./draft-reading";
import { DraftReminderLater } from "./DraftReminderLater";
import { PART_MS } from "./LeftToDoLater";
import { awayOffered, leagueSays, readyFor } from "./GetReady";
import { Icon, type IconName } from "./Icon";
import { cleanSetup, loadSetup, type LeagueSetup } from "./league-setup";
import { LEFT_CSS, LOOSE_CSS } from "./left-to-do.styles";
import { boardFix, READY_HREF } from "./links-to";
import { isOpen, leagueKey, loadReady, type Fix, type Item, type Ready } from "./ready";
import { keptSetups } from "./setups";
import { OPENS_IN_SUMMER, waitsForSummer } from "./summer-wait";

/** For a page that loads this part by itself and has no other use for the reading. */
export { readDraftReadings } from "./draft-reading";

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
  /** Makes `league` the one the Board shows, then opens the Board (at a field of its form). */
  readonly onBoard: (at?: Fix) => void;
  /** The key to ask about phone reminders with ("" for a sign-in). Left out, or for a league
   * whose draft has no reminder, no switch is shown. */
  readonly token?: string | undefined;
  /** As `token`, where no reminder switch is wanted: the key to read unread settings with. */
  readonly readToken?: string | undefined;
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

type OnBoard = LeftToDoProps["onBoard"];

/** A link to the Board's form, which first makes this the Board's league. */
function FixLink(props: {
  readonly at: Fix;
  readonly onBoard: OnBoard;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <a
      href={boardFix(props.at)}
      onClick={(event) => {
        event.preventDefault();
        props.onBoard(props.at);
      }}
    >
      {props.children}
    </a>
  );
}

/** A thing with nothing to tick: what there is to know, and the way to set it if there is one. */
function Note({ item, onBoard }: { readonly item: Item; readonly onBoard: OnBoard }) {
  return (
    <li data-mark="note">
      <small>
        {item.text}
        {item.fix === undefined ? null : (
          <>
            {" "}
            <FixLink at={item.fix.at} onBoard={onBoard}>
              {item.fix.label}
            </FixLink>
          </>
        )}
      </small>
    </li>
  );
}

function Row(props: { readonly item: Item; readonly onBoard: OnBoard }): JSX.Element {
  const { item, onBoard } = props;
  const { mark, link, fix } = item;
  if (mark === "note") return <Note item={item} onBoard={onBoard} />;
  if (mark === "done") {
    return (
      <li data-mark={mark}>
        <span class="otd-mark">
          <Icon name={MARKS.done} size={18} />
        </span>
        {item.text}
      </li>
    );
  }
  const words = (
    <>
      {taskOf(item)}
      {saysMore(item) ? <small>{item.text}</small> : null}
    </>
  );
  return (
    <li data-mark={mark}>
      <span class="otd-mark">
        <Icon name={MARKS[mark]} size={18} />
      </span>
      {link !== undefined ? (
        <a href={link.href}>{words}</a>
      ) : fix !== undefined ? (
        <FixLink at={fix.at} onBoard={onBoard}>
          {words}
        </FixLink>
      ) : (
        // Done away from here (ESPN): nothing to press.
        <span class="otd-also">{words}</span>
      )}
      {link === undefined && fix === undefined ? null : <Icon name="chevron-right" />}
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
            {item.link === undefined ? null : (
              <>
                {" "}
                <a href={item.link.href}>{item.link.label}</a>
              </>
            )}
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
  const ready = readyFor({
    setup,
    ready: loadReady(props.storage),
    readings: props.readings,
    ...leagueSays(props.storage, setup.source),
  });
  return ready === null || !ready.checked ? null : ready.items.filter(isOpen).length;
}

/** A list's rows: how many things are left, everything still open (what is counted first,
 * then what is optional), and what is done. */
function shown(items: readonly Item[]) {
  const count = items.filter(isOpen).length;
  const undone = items.filter((item) => item.mark !== "done" && item.mark !== "note");
  const first = [...undone.filter(isOpen), ...undone.filter((item) => !isOpen(item))];
  const all: readonly Item[] =
    count === 0 ? [{ mark: "done", text: "You're all set for draft night" }, ...first] : first;
  return {
    count,
    rows: [...all, ...items.filter((item) => item.mark === "note")],
    done: items.filter((item) => item.mark === "done"),
  };
}

const titleId = ({ of, league }: LeftToDoProps): string =>
  of === undefined ? "otd-left-title" : `otd-left-title-${league}`;

const named = (props: LeftToDoProps) =>
  props.of === undefined
    ? { "aria-labelledby": titleId(props) }
    : { "aria-label": `Left to do for ${props.of}` };

const AWAY: Also = {
  icon: "clock",
  name: "Can't make it?",
  text: "Set up your draft beforehand",
  href: "/app/away/",
};

/** The list, its date checks and what goes under it, from what is kept and was read. */
function listNow(props: LeftToDoProps, readings: Readings | undefined) {
  const setup = setupNow(props);
  const input = {
    setup,
    ready: loadReady(props.storage),
    readings,
    ...leagueSays(props.storage, setup.source),
    ...(props.now === undefined ? {} : { now: props.now }),
  };
  const mine = leagueKey(setup.source) === props.league;
  const ready: Ready | null = mine ? readyFor(input) : null;
  const away = mine && awayOffered(input) ? [AWAY] : [];
  return { ready, under: [...(props.also ?? []), ...away] };
}

/** Opened at the list's address: the list of the league in use comes into view. */
function useAsked(here: boolean): RefObject<HTMLElement | null> {
  const section = useRef<HTMLElement>(null);
  useEffect(() => {
    if (here && listAsked()) section.current?.scrollIntoView?.({ block: "start" });
  }, [here]);
  return section;
}

/** Whether the address asks for the list. */
export const listAsked = (): boolean => location.hash === new URL(READY_HREF, location.href).hash;

/** Whether `league` is the one in use: with several drafts, the list that was asked for. */
export const inUse = (storage: TextStore, league: string): boolean =>
  leagueKey(loadSetup(storage).source) === league;

/** The phone reminders, which know the drafts of Sleeper and ESPN leagues only. */
function Reminders(props: LeftToDoProps): JSX.Element | null {
  const { token, league, storage } = props;
  if (token === undefined || props.of !== undefined || league.startsWith("yahoo:")) return null;
  return (
    <DraftReminderLater
      serverUrl={location.origin}
      token={token}
      fetch={(url, init) => fetch(url, init)}
      storage={storage}
    />
  );
}

/** Whether `league` (`sleeper:123`) is the one in use and nothing of its settings was read:
 * chosen on the League page, and no prep page opened since. */
function unread(storage: TextStore, league: string): boolean {
  const { source, settingsRead } = loadSetup(storage);
  if (source.kind !== "sleeper" && source.kind !== "espn") return false;
  return !settingsRead && `${source.kind}:${source.id}` === league;
}

/** Reads such a league's settings, once a visit; `null` when there is nothing to read. The
 * reader's code is only fetched when there is. */
export function readFirst(storage: TextStore, league: string, token: string): Promise<void> | null {
  if (!unread(storage, league)) return null;
  return import("./read-league")
    .then((part) => part.readOnce(storage, league, token))
    .catch(() => undefined); // the code didn't load: the list stays as it is
}

/** True while the list waits for those settings, so that it doesn't say they weren't read
 * and then change its mind (#3328). */
function useLeagueRead(storage: TextStore, league: string, token: string | undefined): boolean {
  const wanted = token !== undefined && unread(storage, league);
  // The league nobody waits for any longer, and a count that redraws when its answer is in.
  const [waited, setWaited] = useState("");
  const [, setAnswered] = useState(0);
  useEffect(() => {
    if (!wanted) return;
    let live = true;
    const late = setTimeout(() => live && setWaited(league), PART_MS);
    void readFirst(storage, league, token)?.then(() => {
      clearTimeout(late);
      if (!live) return;
      setWaited(league);
      setAnswered((n) => n + 1);
    });
    return () => {
      live = false;
      clearTimeout(late);
    };
  }, [league, wanted, token]);
  return wanted && waited !== league;
}

export function LeftToDo(props: LeftToDoProps): JSX.Element | null {
  const { storage, league, read } = props;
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
  const section = useAsked(inUse(storage, league));
  const reading = useLeagueRead(storage, league, props.readToken ?? props.token);
  if (reading) return null;
  const { ready, under } = listNow(props, readings);
  const above = props.first === undefined ? null : <AlsoRow row={props.first} />;
  const also = under.map((row) => <AlsoRow key={row.name} row={row} />);
  // The Board is on another league, so there is nothing to list until it is on this one.
  if (ready === null) {
    return (
      <section class="ots-card otd-left" ref={section} {...named(props)}>
        <style>{LEFT_CSS}</style>
        <div class="otd-left-head">
          <h2 id={titleId(props)}>Before draft night</h2>
        </div>
        <ul class="otd-rows">
          {above}
          <li>
            <a
              href="/app/board/"
              onClick={(event) => {
                event.preventDefault();
                props.onBoard();
              }}
            >
              Get ready for this draft
            </a>
            <Icon name="chevron-right" />
          </li>
          {also}
        </ul>
      </section>
    );
  }
  const { count, rows, done } = shown(ready.items);
  return (
    <section class="ots-card otd-left" ref={section} {...named(props)}>
      <style>{LEFT_CSS}</style>
      <div class="otd-left-head">
        {/* A count of a league nothing was read of would be a guess. */}
        <h2 id={titleId(props)}>
          {count === 0 || !ready.checked
            ? "Before draft night"
            : `${count} ${count === 1 ? "thing" : "things"} left to do`}
        </h2>
      </div>
      <ul class="otd-rows">
        {above}
        {rows.map((item) => (
          <Row key={item.text} item={item} onBoard={props.onBoard} />
        ))}
        {also}
      </ul>
      <Done items={done} />
      <Reminders {...props} />
    </section>
  );
}

/** The list for the league saved here, on a Draft page with no draft card of its own: nothing
 * for settings that were only typed, or a league that has drafted. */
export function SavedList(props: Pick<LeftToDoProps, "storage" | "read" | "token">) {
  const setup = loadSetup(props.storage);
  if (waitsForSummer(setup, props.storage))
    return <p class="ots-league-note ots-league-waits">{OPENS_IN_SUMMER}</p>;
  const league = leagueKey(setup.source);
  if (league === null || readyFor({ setup, ready: loadReady(props.storage) }) === null) return null;
  return (
    <>
      <style>{LOOSE_CSS}</style>
      <LeftToDo
        {...props}
        league={league}
        onBoard={(at) => location.assign(at === undefined ? "/app/board/" : boardFix(at))}
      />
    </>
  );
}
