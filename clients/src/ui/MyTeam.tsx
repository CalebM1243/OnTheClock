/**
 * The footer bar and the "My team" sheet: what the person has drafted, laid out in the
 * league's slots, and (behind "Not my team?") the choice of team. The wording and the
 * layout are decided in `core/my-team.ts`; this only draws them.
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { MyTeamView } from "../core/view";
import type { SheetRow } from "../core/my-team";

/** Whether focus is inside `element`, also when it is in a shadow root (the extension's
 * panel is in a closed one, where `document.activeElement` is only the host). */
function focusIn(element: HTMLElement): boolean {
  const root = element.getRootNode() as Document | ShadowRoot;
  const active = root.activeElement;
  return active !== null && element.contains(active);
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
  if (me.needs.length === 0) return "Lineup filled";
  if (!me.finished) return `Need ${me.needs.join(", ")}`;
  if (me.bestBall) return `${me.needs.join(", ")} open`; // no waivers to fill it from
  const them = me.needs.length === 1 && !/^\d/.test(me.needs[0] ?? "") ? "it" : "them";
  return `${me.needs.join(", ")} open: fill ${them} from waivers`;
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
        <span class="otc-foot-title">{me.sheet.summary}</span>
        <span class="otc-foot-text" title={needs}>
          {needs}
        </span>
      </span>
      <span class="otc-foot-arrow" aria-hidden="true">
        {sheet.open ? "▾" : "▴"}
      </span>
    </button>
  );
}

function Row({ row }: { readonly row: SheetRow }) {
  const open = row.name === null;
  return (
    <li class="otc-sheet-row" data-open={String(open)}>
      <span class="otc-sheet-slot">{row.slot}</span>
      <span class="otc-sheet-player">
        {open ? "open" : row.name}
        {!open && row.position !== null && row.position !== row.slot ? (
          <span class="otc-sheet-pos"> · {row.position}</span>
        ) : null}
      </span>
      <span class="otc-sheet-pick num">{row.pick ?? ""}</span>
    </li>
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
  const [picking, setPicking] = useState(false);
  const roster = me.sheet;
  return (
    <section
      class="otc-sheet"
      id={sheet.id}
      aria-label="My team"
      tabIndex={-1}
      ref={sheet.sheetRef}
    >
      <div class="otc-sheet-head">
        <h2 class="otc-sheet-title">{roster.summary}</h2>
        <button type="button" class="otc-btn" onClick={sheet.close}>
          Close
        </button>
      </div>
      {picking ? (
        <div class="otc-sheet-picker">
          <button type="button" class="otc-btn" onClick={() => setPicking(false)}>
            Back to my team
          </button>
          <div onClick={() => setPicking(false)}>{props.picker}</div>
        </div>
      ) : (
        <>
          {roster.byPosition ? (
            <p class="otc-sheet-note">
              {me.needs.length === 0
                ? "Lineup filled."
                : `Open starting slots: ${me.needs.join(", ")}.`}
            </p>
          ) : null}
          <ul class="otc-sheet-rows" aria-label={roster.byPosition ? "Players" : "Starting lineup"}>
            {roster.rows.map((row, index) => (
              <Row row={row} key={index} />
            ))}
          </ul>
          {roster.byPosition ? null : <Bench roster={roster} />}
          <div class="otc-sheet-foot">
            <span>Following {me.name}</span>
            <button type="button" class="otc-btn" onClick={() => setPicking(true)}>
              Not my team?
            </button>
          </div>
        </>
      )}
    </section>
  );
}

function Bench({ roster }: { readonly roster: MyTeamView["sheet"] }) {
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
          <Row row={row} key={index} />
        ))}
        {roster.benchOpen > 0 ? (
          <li class="otc-sheet-row" data-open="true">
            <span class="otc-sheet-slot">bench</span>
            <span class="otc-sheet-player">{roster.benchOpen} open</span>
            <span class="otc-sheet-pick" />
          </li>
        ) : null}
      </ul>
    </>
  );
}
