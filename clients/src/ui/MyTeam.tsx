/**
 * The footer bar and the "My team" sheet: what the person has drafted, laid out in the
 * league's slots, and (behind "Not my team?") the choice of team. The wording and the
 * layout are decided in `core/my-team.ts`; this only draws them.
 */
import type { ComponentChildren, JSX } from "preact";
import { createContext } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";

import { byeOf, mostOff, type ByeList } from "../core/byes";
import type { MyTeamView, OnBlockView } from "../core/view";
import type { SheetRow } from "../core/my-team";
import { RISE, SETTLE, useMove } from "./motion";
import { Pos } from "./words";
import { Pic } from "./pics";
import type { PicPlayer, PicSize } from "./PlayerPic";
import { useBackCloses } from "./back-closes";

/** Whether focus is inside `element`, also when it is in a shadow root (the extension's
 * panel is in a closed one, where `document.activeElement` is only the host). */
export function focusIn(element: HTMLElement): boolean {
  const root = element.getRootNode() as Document | ShadowRoot;
  const active = root.activeElement;
  return active !== null && element.contains(active);
}

/** What the website adds to the roster's rows; the extension gives nothing, so its rows
 * stay pictures and it carries none of the player view. */
export interface TeamPlayers {
  /** The row's picture, as a way into his details. */
  readonly picture: (row: SheetRow & { name: string; playerId: string }) => JSX.Element;
  /** The same for the player up for bids. */
  readonly block?: (block: OnBlockView, name: string) => JSX.Element;
  /** A picture anywhere else in the panel, `of` the row it stands in (for his numbers). */
  readonly face?: (player: PicPlayer, size: PicSize, of?: object) => JSX.Element;
  /** A name that opens the player, in the list of who nobody took. */
  readonly name?: (player: PicPlayer) => JSX.Element;
  /** The person's turn has started: anything over the advice must go. */
  readonly myTurn: () => void;
}

export const TeamPlayersContext = createContext<TeamPlayers | null>(null);

/** Given by the website, and by the extension's panel in ESPN's room (#2810). */
export const ByesContext = createContext<ByeList | null>(null);

// Set by the extension's build, which shows no pictures and opens no player view.
declare const __OTC_NO_PICTURES__: boolean | undefined;

/** His picture; a way into his details where the website says so. */
export function Face(props: {
  readonly player: PicPlayer;
  readonly size: PicSize;
  readonly of?: object | undefined;
}): JSX.Element {
  // A build constant, so the hook's order never changes.
  const face =
    typeof __OTC_NO_PICTURES__ === "undefined" ? useContext(TeamPlayersContext)?.face : undefined;
  const { player, size } = props;
  return face ? face(player, size, props.of) : <Pic player={player} size={size} />;
}

/** What the panel needs to run the sheet: whether it is open, and the ways to change it. */
export interface TeamSheetControl {
  readonly open: boolean;
  readonly toggle: () => void;
  /** Close it, with focus back on the footer button (the person closed it). */
  readonly close: () => void;
  readonly footerRef: { current: HTMLButtonElement | null };
  readonly sheetRef: { current: HTMLElement | null };
  readonly id: string;
  /** Escape closes it. */
  readonly onKeyDown: (event: KeyboardEvent) => void;
}

/** The sheet's open state. It closes by itself when the person's turn starts (the clock
 * and the advice are what they need then), and focus moves into the sheet when it
 * opens and back to the footer when the person closes it. */
export function useTeamSheet(id: string, myTurn: boolean, hasTeam: boolean): TeamSheetControl {
  const [open, setOpen] = useState(false);
  const footerRef = useRef<HTMLButtonElement | null>(null);
  const sheetRef = useRef<HTMLElement | null>(null);
  const shown = open && hasTeam;
  useBackCloses(shown, () => {
    // As its own button does: a keyboard that stood in the sheet goes back to the bar.
    const sheet = sheetRef.current;
    if (sheet !== null && focusIn(sheet)) footerRef.current?.focus();
    setOpen(false);
  });
  const players = useContext(TeamPlayersContext);
  useEffect(() => {
    if (myTurn) players?.myTurn();
  }, [myTurn]);
  useEffect(() => {
    if (!shown) return;
    // Focus without scrolling (it would scroll every box around the sheet, the Practice
    // page included), then bring the title row into view: in a window shorter than the
    // sheet, focus alone would show its end.
    sheetRef.current?.focus({ preventScroll: true });
    sheetRef.current?.querySelector(".otc-sheet-head")?.scrollIntoView?.({ block: "nearest" });
  }, [shown]);
  useEffect(() => {
    if (!myTurn) return;
    // Closing by itself must not drop the person's place: if focus is in the sheet, it goes
    // to the clock's heading (the sheet is about to go). Otherwise focus is left alone.
    const sheet = sheetRef.current;
    if (sheet !== null && focusIn(sheet)) {
      sheet.closest(".otc")?.querySelector<HTMLElement>(".otc-clock-head")?.focus();
    }
    setOpen(false);
  }, [myTurn]);
  // Another team chosen (the old team's view is gone for a moment): start closed.
  useEffect(() => {
    if (!hasTeam) setOpen(false);
  }, [hasTeam]);
  const close = (): void => {
    setOpen(false);
    footerRef.current?.focus();
  };
  const toggle = (): void => (shown ? close() : setOpen(true));
  const onKeyDown = (event: KeyboardEvent): void => {
    if (event.key !== "Escape" || !shown) return;
    event.stopPropagation();
    close();
  };
  return { open: shown, toggle, close, footerRef, sheetRef, id, onKeyDown };
}

/** What the bar says about open starting slots: during the draft they are needs, once
 * it is over they are for the waiver wire. */
export function footerNeeds(me: MyTeamView): string {
  if (me.rookie) {
    const none = me.sheet.summary.startsWith("Your") ? "No picks yet" : "";
    return me.roster.map((line) => line.name).join(", ") || none;
  }
  if (me.needs.length === 0) return "Lineup filled";
  if (!me.finished) return `Need ${me.needs.join(", ")}`;
  if (me.bestBall) return `${me.needs.join(", ")} open`; // no waivers to fill it from
  const them = me.needs.length === 1 && !/^\d/.test(me.needs[0] ?? "") ? "it" : "them";
  return `${me.needs.join(", ")} open: fill ${them} from waivers`;
}

/** More starting slots than this and the strip shows only its colors, not the letters. */
const STRIP_WITH_LETTERS = 10;

/** One slot of the strip; it settles when a player fills it. */
function Slot({ row, letters }: { readonly row: SheetRow; readonly letters: boolean }) {
  const slot = useMove<HTMLElement>(row.name, row.name === null ? null : SETTLE);
  return (
    <i ref={slot} data-open={String(row.name === null)} data-pos={row.position ?? ""}>
      {letters ? row.slot.replace("SUPERFLEX", "SFLX").replace("FLEX", "FLX") : ""}
    </i>
  );
}

/** The starting lineup in one line: a filled slot in its player's color, an open one as an
 * empty frame. The words above it say the same, so it is hidden from screen readers. */
function SlotStrip({ me }: { readonly me: MyTeamView }) {
  const { rows, byPosition } = me.sheet;
  // A rookie draft lists only the picks made, a chip each.
  if ((byPosition && !me.rookie) || rows.length === 0) return null;
  const letters = rows.length <= STRIP_WITH_LETTERS;
  return (
    <span class="otc-strip" aria-hidden="true">
      {rows.map((row, index) => (
        <Slot key={index} row={row} letters={letters} />
      ))}
    </span>
  );
}

/** The bar under the panel: how full the team is and what it still needs. The whole bar
 * opens the sheet. */
export function TeamFooter(props: { readonly me: MyTeamView; readonly sheet: TeamSheetControl }) {
  const { me, sheet } = props;
  const needs = footerNeeds(me);
  return (
    <button
      type="button"
      class="otc-foot"
      ref={sheet.footerRef}
      aria-expanded={sheet.open}
      aria-controls={sheet.id}
      onClick={sheet.toggle}
    >
      <span class="otc-foot-main">
        <span class="otc-foot-line">
          <span class="otc-foot-title">{me.sheet.summary}</span>{" "}
          <span
            class="otc-foot-text"
            title={needs}
            data-need={!me.finished && me.needs.length > 0 ? "" : undefined}
          >
            {needs}
          </span>
        </span>
        <SlotStrip me={me} />
      </span>
      <svg
        class="otc-foot-arrow"
        width="20"
        height="20"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
        aria-hidden="true"
      >
        <path d={sheet.open ? "m6 9 6 6 6-6" : "m18 15-6-6-6 6"} />
      </svg>
    </button>
  );
}

function Bye({ week, dot }: { readonly week: number | null; readonly dot: boolean }) {
  if (week === null) return null;
  return (
    <span class="otc-sheet-pos">
      {dot ? " · " : null}
      <span class="otc-sheet-bye">
        <span aria-hidden="true">Bye {week}</span>
        <span class="otc-sr">bye week {week}</span>
      </span>
    </span>
  );
}

function Row(props: {
  readonly row: SheetRow;
  readonly clubs: boolean;
  readonly bye: number | null;
  /** There is a schedule, so every name has its second line. */
  readonly lined: boolean;
}) {
  const { row, clubs, bye, lined } = props;
  const open = row.name === null;
  const line = useMove<HTMLLIElement>(row.name, open ? null : RISE);
  const players = useContext(TeamPlayersContext);
  return (
    <li
      class={`otc-sheet-row${players === null ? "" : " ot-taps"}`}
      data-open={String(open)}
      ref={line}
    >
      <span class="otc-sheet-slot">
        {/* Listed by position, the line under the name says the position already. */}
        {clubs && row.slot === row.position ? null : row.slot === "SUPERFLEX" ? (
          <>
            <span aria-hidden="true">SFLX</span>
            <span class="otc-sr">{row.slot}</span>
          </>
        ) : (
          row.slot
        )}
      </span>
      {row.name === null || row.playerId === null ? (
        <span class="otc-sheet-hole" aria-hidden="true" />
      ) : players !== null ? (
        players.picture({ ...row, name: row.name, playerId: row.playerId })
      ) : (
        <Pic
          player={{
            playerId: row.playerId,
            name: row.name,
            position: row.position,
            team: row.nflTeam,
          }}
          size="s"
        />
      )}
      <Who row={row} clubs={clubs} bye={bye} lined={lined} />
      <span class="otc-sheet-pick num">{row.pick ?? ""}</span>
    </li>
  );
}

/** The name, with where he plays and when he is off. */
function Who(props: {
  readonly row: SheetRow;
  readonly clubs: boolean;
  readonly bye: number | null;
  readonly lined: boolean;
}) {
  const { row, clubs, bye, lined } = props;
  if (row.name === null) return <span class="otc-sheet-player">open</span>;
  return (
    <span class="otc-sheet-player">
      {row.name}
      {clubs ? <Club row={row} bye={bye} /> : <Under row={row} bye={bye} lined={lined} />}
    </span>
  );
}

/** Where the slot doesn't say it, the position; and the week off. With a schedule these
 * have a line of their own in every row, so the column is even. */
function Under(props: {
  readonly row: SheetRow;
  readonly bye: number | null;
  readonly lined: boolean;
}) {
  const { row, bye, lined } = props;
  const pos = row.position !== null && row.position !== row.slot ? row.position : null;
  const words = (
    <>
      {pos === null ? null : (
        <span class="otc-sheet-pos">
          {lined ? null : " · "}
          <Pos position={pos} />
        </span>
      )}
      <Bye week={bye} dot={pos !== null || !lined} />
    </>
  );
  if (!lined) return words;
  // A no-break space holds the line of a player with neither.
  return <span class="otc-sheet-club">{pos === null && bye === null ? "\u00a0" : words}</span>;
}

/** The player's position and NFL team, on their own line under the name. */
function Club({ row, bye }: { readonly row: SheetRow; readonly bye: number | null }) {
  return (
    <span class="otc-sheet-club">
      {row.position === null ? null : <Pos position={row.position} />} {row.nflTeam ?? ""}
      <Bye week={bye} dot />
    </span>
  );
}

/** The roster in its slots, whose team it is, and the way to choose another one: what the
 * sheet and the computer's column both show. */
export function Roster(props: {
  readonly me: MyTeamView;
  readonly picker: ComponentChildren;
  /** Each row also says the player's position and NFL team. */
  readonly clubs?: boolean;
}) {
  const { me } = props;
  const clubs = props.clubs === true;
  const [picking, setPicking] = useState(false);
  const roster = me.sheet;
  const list = useContext(ByesContext);
  // A rookie draft's team isn't the season's team.
  const byeFor = (row: SheetRow): number | null =>
    me.rookie ? null : byeOf(list, me.season, row.nflTeam);
  const lined = !me.rookie && list !== null && list.season === me.season;
  const off = mostOff(
    [...roster.rows, ...roster.bench].filter((row) => row.name !== null).map(byeFor),
  );
  if (picking) {
    return (
      <div class="otc-sheet-picker">
        <button type="button" class="otc-btn" onClick={() => setPicking(false)}>
          Back to my team
        </button>
        <div onClick={() => setPicking(false)}>{props.picker}</div>
      </div>
    );
  }
  return (
    <>
      {roster.byPosition && !me.rookie ? (
        <p class="otc-sheet-note">
          {me.needs.length === 0
            ? "Lineup filled."
            : `Open starting slots: ${me.needs.join(", ")}.`}
        </p>
      ) : null}
      <ul class="otc-sheet-rows" aria-label={roster.byPosition ? "Players" : "Starting lineup"}>
        {roster.rows.map((row, index) => (
          <Row row={row} clubs={clubs} bye={byeFor(row)} lined={lined} key={index} />
        ))}
      </ul>
      {roster.byPosition ? null : (
        <Bench roster={roster} clubs={clubs} byeFor={byeFor} lined={lined} />
      )}
      {off === null ? null : (
        <p class="otc-sheet-note">
          Most off at once: week {off.week}, {off.count} of your players
        </p>
      )}
      <div class="otc-sheet-foot">
        <span>Following {me.name}</span>
        <button type="button" class="otc-btn" onClick={() => setPicking(true)}>
          Not my team?
        </button>
      </div>
    </>
  );
}

/** On a computer, where there is room: the team beside the advice, always in view. */
export function TeamRail(props: {
  readonly me: MyTeamView;
  readonly picker: ComponentChildren;
}): JSX.Element {
  const { me } = props;
  return (
    <aside class="otc-rail otc-rail-team" aria-label="My team">
      <div class="otc-rail-head">
        <h2 class="otc-sheet-title">{me.sheet.summary}</h2>
        {me.sheet.byPosition ? null : <p class="otc-rail-sub">{footerNeeds(me)}</p>}
      </div>
      <Roster me={me} picker={props.picker} />
    </aside>
  );
}

/** The sheet over the panel's body. `picker` is the choice of team, shown instead of the
 * roster once the person says this is not their team. */
export function MySheet(props: {
  readonly me: MyTeamView;
  readonly sheet: TeamSheetControl;
  readonly picker: ComponentChildren;
}): JSX.Element {
  const { me, sheet } = props;
  return (
    <section
      class="otc-sheet"
      id={sheet.id}
      aria-label="My team"
      tabIndex={-1}
      ref={sheet.sheetRef}
    >
      <div class="otc-sheet-head">
        <h2 class="otc-sheet-title">{me.sheet.summary}</h2>
        <button type="button" class="otc-btn" onClick={sheet.close}>
          Close
        </button>
      </div>
      <Roster me={me} picker={props.picker} />
    </section>
  );
}

function Bench(props: {
  readonly roster: MyTeamView["sheet"];
  readonly clubs: boolean;
  readonly byeFor: (row: SheetRow) => number | null;
  readonly lined: boolean;
}) {
  const { roster, clubs, byeFor, lined } = props;
  if (roster.bench.length === 0 && roster.benchOpen === 0) return null;
  if (roster.bench.length === 0) {
    return (
      <p class="otc-sheet-bench">
        <span class="otc-sheet-slot">Bench</span> nobody yet
      </p>
    );
  }
  return (
    <>
      <h3 class="otc-sheet-sub">Bench</h3>
      <ul class="otc-sheet-rows" aria-label="Bench">
        {roster.bench.map((row, index) => (
          <Row row={row} clubs={clubs} bye={byeFor(row)} lined={lined} key={index} />
        ))}
        {roster.benchOpen > 0 ? (
          <li class="otc-sheet-row" data-open="true">
            <span class="otc-sheet-slot">bench</span>
            <span class="otc-sheet-hole" aria-hidden="true" />
            <span class="otc-sheet-player">{roster.benchOpen} open</span>
            <span class="otc-sheet-pick" />
          </li>
        ) : null}
      </ul>
    </>
  );
}
