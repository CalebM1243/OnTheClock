/**
 * "Best free players" on Waivers: the league's free players to browse, the best of each
 * position under its own heading (two beside each other where the card has room) or all of
 * one, each a slim row with his points, this week's or the next weeks' as chosen (#3095), and
 * what adding him would do for the person's team (the Waivers page's own gain and drop, from
 * `/free`). Under "All" those who would help stand first. What the gains share is said once over the list; the figures of a player who
 * helps open his row, with the whole sentence and "Drop someone else". It is read with the
 * page, so the page's height is settled once its answers are in, and again for each position
 * asked for. The look-up field (FindPlayer) opens from the magnifier.
 */
import { defensesAhead } from "../site/links-to";
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { FreePlayerOut, FreePlayersAnswer } from "../core/api.gen";
import { withNames } from "../player/Tap";
import { ProblemRow } from "../site/Problem";
import { about, asShown, ifHePlays, sinceRead } from "./counted";
import { DropChoices } from "./DropChoices";
import { usePlayerPlace } from "../player/Tap";
import type { Asking } from "./find-player";
import { findWished, onFindWish } from "./find-wish";
import {
  doneWord,
  freeGroups,
  gone,
  helps,
  inOrder,
  playsWhen,
  pointsIn,
  takeTabWish,
  type FreeOrder,
} from "./free-groups";
import { keptFree, loadFreeKept, type FreePosition, type FreeRead } from "./free-load";
import { meta } from "./more-meta";
import { AddClaim } from "./my-claims";
import { DefensesFor, meetsOf } from "./Meets";
import { howToAdd } from "./move-row";
import { percent } from "./owned";
import { Half, type RowTag } from "./PlayerRow";
import { ShowAll } from "./ShowAll";
import { takeAsked } from "./still-free";
import { Cut, useOrder } from "./free-order";
import { nextWeeks, overWeeks } from "./weeks";

/** The tabs in their order; the server says which have anyone free. */
const TABS: readonly FreePosition[] = ["QB", "RB", "WR", "TE", "K", "DEF"];
const ALL = "All";

/** How many of one position stand there before "Show all". */
const FIRST = 8;

/** What adding him does for the team, in the trending list's words. "" when it does nothing. */
export function freeWorth(row: FreePlayerOut, weeks: number): string {
  if (row.gain === null || !helps(row)) return "";
  const room =
    row.drop !== null
      ? `, dropping ${row.drop.name}`
      : row.toIr !== null
        ? `, moving ${row.toIr.name} to IR`
        : "";
  const points = `+${row.gain.toFixed(1)} pts for you`;
  if (row.clearsFloor !== false) return `${points}${room}`;
  return `${points} ${overWeeks(weeks)}${room}. Not worth a claim yet`;
}

/** Who makes way for him, as one key and as words; both empty with a spot open. */
function makesWay(row: FreePlayerOut): { readonly key: string; readonly words: string } {
  if (row.drop !== null) {
    return { key: `drop ${row.drop.playerId}`, words: `, after dropping ${row.drop.name}` };
  }
  if (row.toIr !== null) {
    return { key: `ir ${row.toIr.playerId}`, words: `, after moving ${row.toIr.name} to IR` };
  }
  return { key: "", words: "" };
}

/** What the gains on the rows share, said once over them. */
function gainsLead(helpful: readonly FreePlayerOut[], weeks: number): string {
  const when = weeks <= 1 ? "for this week" : `over ${weeks} weeks`;
  const ways = helpful.map(makesWay);
  const same = new Set(ways.map((way) => way.key)).size === 1;
  const room = same ? `${ways[0]?.words ?? ""}.` : ", after your best drop. Tap one to see it.";
  const none = helpful.every((row) => row.clearsFloor === false);
  return `Gains ${when}${room}${none ? " None is worth a claim yet." : ""}`;
}

/** The line over the list: what the gains are, or that nobody listed would help. */
export function freeLead(answer: FreePlayersAnswer, order: FreeOrder = "ahead"): string {
  if (answer.players.length === 0) {
    return answer.position === null
      ? "Nobody we have numbers for is free in your league."
      : "Nobody free at this position.";
  }
  const helpful = answer.players.filter(helps);
  if (helpful.length > 0) return gainsLead(helpful, answer.weeks);
  // With more than one week the two buttons over it say what the list goes by.
  const oneWeek = answer.weeks <= 1;
  if (answer.position === null)
    return `Nobody free would improve your lineup.${oneWeek ? " Best by position:" : ""}`;
  const by = oneWeek ? " In order of expected points this week." : "";
  const last = (order === "week" || oneWeek) && answer.players.some(gone);
  const done = last ? " Those done for this week are last." : "";
  return `None of these would improve your lineup.${by}${done}`;
}

/** The lead, whose player to drop or move opens his view. */
function leadOpen(answer: FreePlayersAnswer, order: FreeOrder): ComponentChildren {
  const lead = freeLead(answer, order);
  const goes = answer.players.flatMap((row) => row.drop ?? row.toIr ?? []);
  return withNames(lead, [goes.find((player) => lead.includes(player.name))]);
}

function tagsOf(row: FreePlayerOut, suggested: boolean): RowTag[] {
  if (suggested) return [{ short: "Suggested above" }];
  return helps(row) && row.clearsFloor !== false ? howToAdd(row.addable, row.player.name) : [];
}

/** The number that leads his row, over what he adds where he helps. In "Would help you" what
 * he adds is itself the number that leads. */
function Figures(props: {
  readonly points: string;
  readonly gain: number | null;
  readonly gainLeads: boolean;
}): JSX.Element {
  const { points, gain } = props;
  if (gain !== null && props.gainLeads)
    return (
      <span class="otl-slim-figs" data-lead="gain">
        <span class="otl-slim-pts">+{gain.toFixed(1)}</span>{" "}
        <span class="otl-slim-gain">for you</span>
      </span>
    );
  return (
    <span class="otl-slim-figs">
      <span class="otl-slim-pts">{points}</span>{" "}
      {gain !== null && <span class="otl-slim-gain">+{gain.toFixed(1)} for you</span>}
    </span>
  );
}

/** "10.9 this week", or "Played" and "Bye" once he can score no more of them. */
const weekWords = (row: FreePlayerOut, when: string): string =>
  gone(row) ? doneWord(row, when) : `${pointsIn(row, "week").toFixed(1)}\u00a0this\u00a0week`;

/** "34 over 3 weeks": small print, so whole points. No number is parted from its words. */
const aheadWords = (row: FreePlayerOut, weeks: number): string =>
  `${Math.round(row.ahead)}\u00a0over\u00a0${weeks}\u00a0weeks`;

/** What stands beside his game: when he plays, then the number that doesn't lead the row. */
function noteOf(row: FreePlayerOut, view: Shown, when: string): string {
  const { order, weeks, gainLeads } = view;
  const player = asShown(row.player);
  const leads = gainLeads && helps(row);
  const plays = gone(row) ? "" : when;
  // Where what he adds leads, the number of the chosen order is the one said here.
  const week = leads ? order === "week" : order === "ahead";
  const parts =
    weeks <= 1
      ? [plays, about(player, leads) ?? ""]
      : week
        ? [plays, weekWords(row, when), ifHePlays(player), sinceRead(player)]
        : [plays, aheadWords(row, weeks), about(player)];
  return parts.filter(Boolean).join(" · ");
}

/** Both numbers in words, for the opened row. */
function bothNumbers(row: FreePlayerOut, weeks: number): string {
  const week =
    row.state === "bye"
      ? "On a bye this week"
      : `${pointsIn(row, "week").toFixed(1)} points expected this week`;
  return weeks <= 1 ? `${week}.` : `${week}, ${row.ahead.toFixed(1)} ${overWeeks(weeks)}.`;
}

/** How owned he is, last on his second line: the first thing to go where space is short. */
function Owned(props: { readonly share: number }): JSX.Element {
  return (
    <span class="otl-owned">
      <span>
        <span class="otl-owned-bar" aria-hidden="true">
          <span style={{ width: `${props.share}%` }} />
        </span>
        {percent(props.share)} owned
      </span>
    </span>
  );
}

/** The same with how often he is started, for the opened row. ESPN's leagues are told the
 * numbers are Sleeper's. */
function ownedSentence(row: FreePlayerOut, espn: boolean): string {
  if (row.owned === undefined) return "";
  const where = espn ? " on Sleeper" : "";
  const started =
    row.started === undefined ? "" : `, started in ${percent(row.started).toLowerCase()}`;
  return `Owned${where} in ${percent(row.owned).toLowerCase()}${started}.`;
}

/** What adding him would do, where the row's figures don't say it: a gain of nothing, or
 * why he can't simply be added. */
function Why({ row, weeks, tags }: Pick<MoreProps, "row" | "weeks" | "tags">): JSX.Element | null {
  const blocked = row.addable === "no" || row.addable === "unknown";
  // There is no hover on a phone to read the tag.
  const reasons = blocked ? (helps(row) ? tags : howToAdd(row.addable, row.player.name)) : [];
  const worth = helps(row)
    ? freeWorth(row, weeks)
    : row.gain !== null && row.gain <= 0
      ? `Wouldn't improve your lineup over the ${nextWeeks(weeks)}.`
      : "";
  return (
    <>
      {worth !== "" && <p>{worth}</p>}
      {reasons.map((tag) => (
        <p key={tag.short}>{tag.full}</p>
      ))}
    </>
  );
}

interface MoreProps {
  readonly id: string;
  readonly row: FreePlayerOut;
  readonly weeks: number;
  readonly tags: readonly RowTag[];
  readonly asking: Asking;
}

type Lately = typeof import("./FreeLately");
let lately: Lately | null = null;

/** His games and the way to his page, fetched when the first row opens. */
function useLately(): Lately | null {
  const [code, setCode] = useState<Lately | null>(lately);
  useEffect(() => {
    if (code !== null) return;
    let live = true;
    void import("./FreeLately").then(
      (module) => {
        lately = module;
        if (live) setCode(module);
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, []);
  return code;
}

/** The opened row: what he would add, his games, and the other drops. */
function More(props: MoreProps): JSX.Element {
  const { row } = props;
  const place = usePlayerPlace();
  const code = useLately();
  const { weeks } = props;
  const drops = helps(row) && row.drop !== null && (
    <DropChoices {...props.asking} add={row.player} />
  );
  return (
    <div id={props.id} class="otl-slim-more">
      <Why row={row} weeks={weeks} tags={props.tags} />
      <p>{bothNumbers(row, weeks)}</p>
      <AddClaim row={row} />
      {row.owned !== undefined && <p>{ownedSentence(row, props.asking.platform === "espn")}</p>}
      {place === null ? (
        drops
      ) : code === null ? (
        <>
          <div class="otl-lately" />
          {drops}
        </>
      ) : (
        <code.default place={place} row={row}>
          {drops}
        </code.default>
      )}
    </div>
  );
}

/** How the rows are shown. */
interface Shown {
  readonly weeks: number;
  readonly order: FreeOrder;
  /** Under "Would help you": what he adds is the big number. */
  readonly gainLeads: boolean;
}

/** The big number, and what a screen reader hears after it. */
function leading(row: FreePlayerOut, view: Shown, when: string): readonly [string, string] {
  if (view.order === "ahead") return [row.ahead.toFixed(1), `points ${overWeeks(view.weeks)}`];
  if (gone(row)) return [doneWord(row, when), "this week"];
  return [pointsIn(row, "week").toFixed(1), "points this week"];
}

function Row(props: {
  readonly row: FreePlayerOut;
  readonly view: Shown;
  readonly suggested: boolean;
  readonly asking: Asking;
  readonly open: boolean;
  readonly onToggle: () => void;
}): JSX.Element {
  const { row, open, view } = props;
  const when = playsWhen(row, Date.now());
  const [points, said] = leading(row, view, when);
  const note = noteOf(row, view, when);
  const tags = tagsOf(row, props.suggested);
  const id = `otl-free-${row.player.playerId.replace(/\W+/g, "-")}`;
  const gain = helps(row) ? row.gain : null;
  const gainLeads = view.gainLeads && gain !== null;
  return (
    <li class="otl-advice otl-slim" data-gone={view.order === "week" && gone(row) ? "" : undefined}>
      <div class="otl-slim-row">
        <Half
          player={row.player}
          text={row.player.name}
          note={note === "" ? null : note}
          marks={tags}
          extra={row.owned !== undefined && <Owned share={row.owned} />}
          meets={meetsOf({ ...row.player, meets: row.meets })}
        />
        <button
          type="button"
          class="otl-slim-open"
          aria-expanded={open}
          aria-controls={open ? id : undefined}
          onClick={props.onToggle}
        >
          <Figures points={points} gain={gain} gainLeads={gainLeads} />
          <span class="ot-sr">
            {gainLeads ? "" : ` ${said}`}, {row.player.name}
          </span>
        </button>
      </div>
      {open && <More id={id} row={row} weeks={view.weeks} tags={tags} asking={props.asking} />}
    </li>
  );
}

/** Each position's answer, read once per position and kept while the card stands. */
function useFree(asking: Asking, position: FreePosition | null) {
  const [reads, setReads] = useState<ReadonlyMap<string, FreeRead>>(new Map());
  const [attempt, setAttempt] = useState(0);
  const key = position ?? ALL;
  const asked = useRef(new Set<string>());
  useEffect(() => {
    if (asked.current.has(key)) return;
    asked.current.add(key);
    let live = true;
    void loadFreeKept(asking, position).then((read) => {
      if (live) setReads((before) => new Map(before).set(key, read));
      else asked.current.delete(key);
    });
    return () => {
      live = false;
    };
    // The league is the card's `key`: another league is another card.
  }, [key, attempt]);
  const again = (): void => {
    asked.current.delete(key);
    setReads((before) => {
      const next = new Map(before);
      next.delete(key);
      return next;
    });
    setAttempt((n) => n + 1);
  };
  // Until this card's own read is back, the list as it was read earlier on this visit.
  return {
    read: reads.get(key) ?? keptFree(asking, position),
    first: reads.get(ALL) ?? keptFree(asking, null),
    again,
  };
}

/** The positions to offer: all six until the first answer says which have anyone free. */
function tabsOf(first: FreeRead | null): readonly FreePosition[] {
  if (first?.kind !== "ok") return TABS;
  const free = new Set(first.answer.positions);
  return TABS.filter((tab) => free.has(tab));
}

interface Opened {
  readonly opened: string | null;
  readonly onOpen: (id: string | null) => void;
}

/** Rows of the list, one of them open at a time. */
function Rows(
  props: Opened & {
    readonly rows: readonly FreePlayerOut[];
    readonly view: Shown;
    readonly asking: Asking;
    readonly suggested: ReadonlySet<string> | undefined;
  },
): JSX.Element {
  const { opened } = props;
  return (
    <ol class="otl-jobs">
      {props.rows.map((row) => (
        <Row
          key={row.player.playerId}
          row={row}
          view={props.view}
          asking={props.asking}
          suggested={props.suggested?.has(row.player.playerId) === true}
          open={opened === row.player.playerId}
          onToggle={() => props.onOpen(opened === row.player.playerId ? null : row.player.playerId)}
        />
      ))}
    </ol>
  );
}

/** "All": those who would help, then each position under its heading. */
function Groups(
  props: Opened & {
    readonly answer: FreePlayersAnswer;
    readonly players: readonly FreePlayerOut[];
    readonly order: FreeOrder;
    readonly asking: Asking;
    readonly suggested: ReadonlySet<string> | undefined;
    readonly onAll: (position: FreePosition) => void;
  },
): JSX.Element {
  const { order } = props;
  const { weeks } = props.answer;
  return (
    <div class="otl-free-groups">
      <div class="otl-free-grid">
        {freeGroups(props.players, order).map((group) => {
          const { position, title } = group;
          return (
            <div key={title} class="otl-free-group" data-help={position === null ? "" : undefined}>
              <div class="otl-free-group-head">
                <h3>{title}</h3>
                {position !== null && (
                  <button
                    type="button"
                    aria-label={`All ${title.toLowerCase()}`}
                    onClick={() => props.onAll(position)}
                  >
                    All
                  </button>
                )}
              </div>
              <Rows
                {...props}
                rows={group.rows}
                view={{ order, weeks, gainLeads: position === null }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}

/** The list's lead and its players: grouped for "All", one long list for a position. */
function List(
  props: Opened & {
    readonly answer: FreePlayersAnswer;
    readonly asking: Asking;
    readonly position: FreePosition | null;
    readonly still: boolean;
    readonly order: FreeOrder;
    readonly onOpenTab: ((id: string) => void) | undefined;
    readonly suggested: ReadonlySet<string> | undefined;
    readonly onAll: (position: FreePosition) => void;
  },
): JSX.Element {
  const { answer, position, order } = props;
  const { weeks } = answer;
  const still = answer.inPlay && props.still;
  const players = still ? answer.players.filter((row) => row.state === "ahead") : answer.players;
  return (
    <>
      <p class="otl-free-lead">
        {players.length === 0 && answer.players.length > 0
          ? "Nobody listed here still plays this week."
          : leadOpen({ ...answer, players }, order)}
      </p>
      {players.length > 0 && position === null && <Groups {...props} players={players} />}
      {players.length > 0 && position !== null && (
        // One position is a long list: its first rows, then the rest on request.
        <ShowAll
          key={`${position} ${still}`}
          items={inOrder(players, order)}
          what="players"
          first={FIRST}
        >
          {(shown) => <Rows {...props} rows={shown} view={{ order, weeks, gainLeads: false }} />}
        </ShowAll>
      )}
      {position !== null && order === "week" && weeks > 1 && (
        <Cut listed={answer.players.length} weeks={weeks} onOpenTab={props.onOpenTab} />
      )}
      {props.asking.platform === "espn" &&
        answer.players.some((row) => row.owned !== undefined) && (
          <p class="otl-note">Owned is on Sleeper.</p>
        )}
    </>
  );
}

/** The positions, whose points, and "Still to play" while games are on. */
function Tools(props: {
  readonly tabs: readonly (FreePosition | null)[];
  readonly chosen: FreePosition | null;
  readonly onChoose: (tab: FreePosition | null) => void;
  readonly points: JSX.Element | null;
  readonly inPlay: boolean;
  readonly still: boolean;
  readonly onStill: (still: boolean) => void;
}): JSX.Element {
  return (
    <div class="otl-free-tools">
      <PositionTabs tabs={props.tabs} chosen={props.chosen} onChoose={props.onChoose} />
      {props.points}
      {props.inPlay && (
        <label class="otl-free-still">
          <input
            type="checkbox"
            checked={props.still}
            onChange={(event) => props.onStill(event.currentTarget.checked)}
          />
          <span>
            Still to play<span class="ot-sr"> this week</span>
          </span>
        </label>
      )}
    </div>
  );
}

/** The magnifier that opens the look-up field. */
function LookButton(props: { readonly open: boolean; readonly onFind: () => void }): JSX.Element {
  return (
    <button
      type="button"
      class="otl-free-look"
      aria-label="Look up a player"
      aria-expanded={props.open}
      onClick={props.onFind}
    >
      <svg viewBox="0 0 16 16" width="18" height="18" aria-hidden="true">
        <circle cx="6.5" cy="6.5" r="4.5" />
        <path d="M10 10l4 4" />
      </svg>
    </button>
  );
}

/** Whether the look-up field is open: from the magnifier, or for a name from site search. */
function useFinding() {
  const [finding, setFinding] = useState(findWished);
  const field = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  useEffect(() => onFindWish(() => setFinding(true)), []);
  useEffect(() => {
    if (finding && pressed.current) field.current?.querySelector("input")?.focus();
  }, [finding]);
  const toggle = (): void => {
    pressed.current = true;
    setFinding((open) => !open);
  };
  return { finding, field, toggle };
}

/** The way to every player of the league, sorted and filtered (AllPlayers.tsx). */
function AllLink(props: { readonly onOpen: (id: string) => void }): JSX.Element {
  return (
    <button type="button" class="otl-refresh" onClick={() => props.onOpen(meta("players").id)}>
      All players
    </button>
  );
}

function PositionTabs(props: {
  readonly tabs: readonly (FreePosition | null)[];
  readonly chosen: FreePosition | null;
  readonly onChoose: (tab: FreePosition | null) => void;
}): JSX.Element {
  return (
    <div class="otl-free-tabs" role="group" aria-label="Position">
      {props.tabs.map((tab) => (
        <button
          key={tab ?? ALL}
          type="button"
          aria-pressed={tab === props.chosen}
          onClick={() => props.onChoose(tab)}
        >
          {tab ?? ALL}
        </button>
      ))}
    </div>
  );
}

/** Under a defense's or a kicker's list: the weeks after this one, on that position. */
function AheadLink({ position }: { readonly position: FreePosition | null }): JSX.Element | null {
  if (position !== "DEF" && position !== "K") return null;
  return (
    <p class="otl-note">
      <a class="ots-asked" href={defensesAhead(position)}>
        Which {position === "DEF" ? "defenses" : "kickers"} to use in the weeks ahead
      </a>
    </p>
  );
}

/** The free players again on Rankings, over every week that is left. */
function RestLink(props: { readonly position: FreePosition | null }): JSX.Element {
  const at = props.position === null ? "" : `&position=${props.position}`;
  return (
    <p class="otl-note">
      <a class="ots-asked" href={`/app/rankings/?show=free&span=rest${at}`}>
        Rest of the season
      </a>
    </p>
  );
}

const answerOf = (read: FreeRead | null): FreePlayersAnswer | null =>
  read?.kind === "ok" ? read.answer : null;

/** Give it the league as its `key`: another league starts again. */
export interface FreeShown {
  readonly answer: FreePlayersAnswer;
  readonly order: FreeOrder;
}

/** The card's ref; with `wanted`, the card is brought into view once. */
function useInView(wanted: boolean) {
  const card = useRef<HTMLElement>(null);
  useEffect(() => {
    if (wanted) card.current?.scrollIntoView?.({ block: "start" });
  }, []);
  return card;
}

function useTold(
  every: FreePlayersAnswer | null,
  order: FreeOrder,
  onShown: ((shown: FreeShown) => void) | undefined,
): void {
  useEffect(() => {
    if (every !== null) onShown?.({ answer: every, order });
  }, [every, order]);
}

export function FreePlayers(
  props: Asking & {
    /** The players a move or a defense card above already suggests. */
    readonly suggested?: ReadonlySet<string>;
    /** The look-up field, under the title. */
    readonly find?: ComponentChildren;
    /** At the card's foot: the tab's fold, where no moves card holds it. */
    readonly foot?: ComponentChildren;
    readonly onOpenTab?: ((id: string) => void) | undefined;
    /** Told the list of every position and the switch's choice, for the bench beside it. */
    readonly onShown?: (shown: FreeShown) => void;
  },
): JSX.Element {
  // Asked for from a spot nobody on the bench fits: that position, still to play.
  const [asked] = useState(takeAsked);
  const [wished] = useState(takeTabWish);
  const [position, setPosition] = useState<FreePosition | null>(asked?.position ?? wished);
  const [still, setStill] = useState(asked !== null);
  const look = useFinding();
  const card = useInView(asked !== null || wished !== null);
  const [opened, setOpened] = useState<string | null>(null);
  const { read, first, again } = useFree(props, position);
  const tabs: readonly (FreePosition | null)[] = [null, ...tabsOf(first)];
  // By the list of every position, so another tab never turns the order round by itself.
  const { order, buttons } = useOrder(answerOf(first) ?? answerOf(read), asked !== null);
  useTold(answerOf(first), order, props.onShown);
  const choose = (tab: FreePosition | null): void => {
    setOpened(null);
    setPosition(tab);
  };
  return (
    <section ref={card} class="ots-card otl-free" aria-labelledby="otl-free-title">
      <div class="otl-free-head">
        <h2 id="otl-free-title">Best free players</h2>
        <div class="otl-free-acts">
          {props.find !== undefined && <LookButton open={look.finding} onFind={look.toggle} />}
          {props.onOpenTab && <AllLink onOpen={props.onOpenTab} />}
        </div>
      </div>
      <Tools
        tabs={tabs}
        chosen={position}
        onChoose={choose}
        points={buttons}
        inPlay={(answerOf(read) ?? answerOf(first))?.inPlay === true}
        still={still}
        onStill={setStill}
      />
      <div ref={look.field} class="otl-free-field" hidden={!look.finding}>
        {props.find}
      </div>
      <AheadLink position={position} />
      <div aria-live="polite" aria-busy={read === null}>
        {read === null && <p class="otl-free-wait">Reading the free players…</p>}
        {read?.kind === "failed" && (
          <ProblemRow part="The free players" message={read.message} onRetry={again} quiet />
        )}
        {read?.kind === "ok" && (
          <DefensesFor league={props} week={read.answer.week} onOpenTab={props.onOpenTab}>
            <List
              answer={read.answer}
              asking={props}
              position={position}
              still={still}
              order={order}
              onOpenTab={props.onOpenTab}
              onAll={(tab) => {
                choose(tab);
                // The button is gone with the groups: its tab takes the focus, in view.
                const tabButtons =
                  card.current?.querySelectorAll<HTMLElement>(".otl-free-tabs button");
                tabButtons?.[tabs.indexOf(tab)]?.focus();
              }}
              suggested={props.suggested}
              opened={opened}
              onOpen={setOpened}
            />
          </DefensesFor>
        )}
      </div>
      {props.platform !== "yahoo" && <RestLink position={position} />}
      {props.foot}
    </section>
  );
}
