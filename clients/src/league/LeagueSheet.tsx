/**
 * The list of leagues over the page (issue #1639): on a phone a sheet from the bottom, as
 * the player view is, on a laptop a panel under "Switch league". The page behind it stays
 * where it is. Loaded on its own a moment after the page (more-loader.tsx); what is in it is
 * Switcher.tsx.
 */
import type { JSX } from "preact";
import { useEffect } from "preact/hooks";

import { Icon } from "../site/Icon";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { LEAGUE_SHEET_CSS } from "./league-sheet.styles";
import type { ChooserProps } from "./LeagueChooser";
import { knownLeagues } from "./league-count";
import { Switcher } from "./Switcher";
import type { TabHistory } from "./tab-history";

/** The least height worth a panel: near the bottom of a low window it opens higher up. */
const LEAST = 240;
const GAP = 8;

/** Under the button on a laptop, its right edge with the button's. In the page's own
 * measures, so it stays with the button while the page scrolls. A phone's styles ignore it. */
function under(dialog: HTMLElement | null, button: HTMLElement | null): void {
  if (dialog === null || button === null) return;
  const at = button.getBoundingClientRect();
  const page = document.documentElement;
  const top = Math.max(GAP, Math.min(at.bottom + GAP, globalThis.innerHeight - LEAST - GAP));
  const set = (name: string, px: number): void =>
    dialog.style.setProperty(name, `${Math.round(px)}px`);
  set("--at-top", top + globalThis.scrollY);
  set("--at-right", Math.max(0, page.clientWidth - at.right));
  set("--at-room", globalThis.innerHeight - top - 2 * GAP);
}

/** The first way to switch for someone in two leagues or more: all of them on one page. */
function AllEntry(props: { readonly onOpen: () => void }): JSX.Element {
  return (
    <ul class="otl-leagues otl-every">
      <li>
        <button type="button" onClick={props.onOpen}>
          <span class="otl-menu-tile">
            <Icon name="list-ordered" size={22} />
          </span>
          <span class="otl-team-words">
            <span class="otl-league-name">All your leagues</span>
            <span class="otl-league-meta">What each one needs this week</span>
          </span>
          <Icon name="chevron-right" />
        </button>
      </li>
    </ul>
  );
}

/** Picking a league closes the list first, so the Back button never leads back to it. A tap
 * on another site only changes what the chooser shows. */
function closing(props: ChooserProps, close: (next?: () => void) => void): ChooserProps {
  return {
    ...props,
    onSleeper: (choice) => close(() => props.onSleeper(choice)),
    onEspn: (leagueId) => close(() => props.onEspn(leagueId)),
  };
}

export interface LeagueSheetProps extends ChooserProps {
  readonly tabHistory?: TabHistory | undefined;
  /** "Switch league": the panel opens under it, and closing gives it the focus back. */
  readonly button: HTMLElement | null;
  readonly onClose: () => void;
  /** Opens the page of all leagues; absent for someone in one. */
  readonly onAll?: (() => void) | undefined;
}

export function LeagueSheet(props: LeagueSheetProps): JSX.Element {
  const { button, onAll, onClose, tabHistory } = props;
  const { box, close } = useOverPage({
    tabHistory,
    from: button,
    onClose,
    show: (dialog) => {
      under(dialog, button);
      showDialog(dialog);
      dialog?.focus({ preventScroll: true }); // the list then moves it to the open league
    },
  });
  const slide = useSlide(box, () => close());
  useEffect(() => {
    const again = (): void => under(box.current, button);
    addEventListener("resize", again);
    return () => removeEventListener("resize", again);
  }, [button]);
  // Room for the leagues known of, so the sheet stays as high when their list is in.
  const leagues = Math.min(8, knownLeagues(props.storage));
  return (
    <dialog
      ref={box}
      class="ots-card otl-sheet"
      tabIndex={-1}
      aria-labelledby="otl-sheet-title"
      style={{ "--leagues": leagues }}
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close(); // the page around it
      }}
    >
      <style>{LEAGUE_SHEET_CSS}</style>
      <div class="otl-sheet-head" {...slide}>
        <span class="otl-sheet-grab" aria-hidden="true" />
        <h2 id="otl-sheet-title">Your leagues</h2>
        <button type="button" class="otl-sheet-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div id="otl-chooser" class="otl-sheet-body">
        {onAll !== undefined && <AllEntry onOpen={() => close(onAll)} />}
        <Switcher {...closing(props, close)} />
      </div>
    </dialog>
  );
}
