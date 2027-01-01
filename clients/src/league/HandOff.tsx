/**
 * The hand-off to ESPN or Sleeper (issue #2003): the moves to make there, in order, with one
 * button that opens the league. On coming back the page reads again and ticks off what it
 * sees. It changes nothing on either site itself; with the browser extension an ESPN lineup
 * can be set from here, after a tap and a yes (EspnSet.tsx, issue #2010). Loaded on the first tap (hand-off.ts).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, WaiverAdvice } from "../core/api.gen";
import { Icon } from "../site/Icon";
import { useKnownProbe } from "../site/account-probe";
import { part } from "../site/later";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { CopyText } from "./CopyText";
import {
  handWords,
  lineupLines,
  pickupLines,
  planLineup,
  seating,
  type Line,
  type Looking,
  type Pickup,
} from "./hand-steps";
import { HAND_CSS } from "./hand-off.styles";
import { canAskExtension, type Server } from "./espn-set";
import type { EspnSetProps } from "./EspnSet";
import type { Go } from "./GoLink";
import { LEAGUE_SHEET_CSS } from "./league-sheet.styles";
import { platformLink, siteName } from "./platform-link";
import { browserTabHistory } from "./tab-history";

/** How long after coming back the page reads again, ms: at most four reads a return. An
 * ESPN league only changes when the extension sends it, so one look is enough there. */
export const CHECKS_MS = [0, 5000, 15_000, 30_000];
const ONCE = [0];

export interface HandProps {
  readonly go: Go;
  /** Reads the answer again (a fresh one while the sheet is open). Never throws. */
  readonly check: () => Promise<unknown>;
  readonly onClose: () => void;
  readonly now: () => number;
}

const espnSet = part(
  "espnset",
  () => import("./EspnSet"),
  () => "",
  <span />,
  "espnset",
);

/** Brings the script of "Set my lineup on ESPN": tests wait for it. */
export const loadEspnSet = espnSet.load;

function EspnSetPart(props: EspnSetProps): JSX.Element {
  const got = espnSet.useIt("the button to set your lineup");
  return got.here === null ? got.wait : <got.here.EspnSet {...props} />;
}

const hidden = (): boolean => document.visibilityState === "hidden";

/** Reads again each time the person comes back, until there is nothing left to see. */
function useReturnChecks(times: readonly number[], finished: boolean, check: HandProps["check"]) {
  const [looking, setLooking] = useState<Looking>("before");
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);
  const latest = useRef({ check, finished });
  latest.current = { check, finished };
  const stop = (): void => {
    timers.current.forEach(clearTimeout);
    timers.current = [];
  };
  const run = (at: readonly number[]): void => {
    stop();
    setLooking("checking");
    timers.current = at.map((ms, i) =>
      setTimeout(() => {
        if (hidden() || latest.current.finished) return;
        void latest.current.check().then(() => {
          if (i === at.length - 1) setLooking("looked");
        });
      }, ms),
    );
  };
  useEffect(() => {
    let left = hidden();
    const look = (): void => {
      if (hidden()) {
        left = true;
        stop();
      } else if (left) {
        left = false;
        if (!latest.current.finished) run(times);
      }
    };
    document.addEventListener("visibilitychange", look);
    return () => {
      document.removeEventListener("visibilitychange", look);
      stop();
    };
  }, []);
  useEffect(() => {
    if (finished) stop();
  }, [finished]);
  return { looking, again: () => run(ONCE) };
}

const MARKS = { done: "check", gone: "x", claim: "clock", todo: null } as const;
const SAID = { done: "Done: ", gone: "Gone: ", claim: "Claimed there: ", todo: "" } as const;

function Lines(props: { readonly lines: readonly Line[] }): JSX.Element {
  return (
    <ol class="otl-hand-lines">
      {props.lines.map((line, i) => {
        const mark = MARKS[line.state];
        return (
          <li key={line.id} data-state={line.state}>
            <span class="otl-hand-mark" aria-hidden="true">
              {mark === null ? i + 1 : <Icon name={mark} size={18} />}
            </span>
            <span>
              {line.state !== "todo" && line.state !== "claim" && (
                <span class="ot-sr">{SAID[line.state]}</span>
              )}
              {line.text}
              {line.note !== undefined && <small>{line.note}</small>}
            </span>
          </li>
        );
      })}
    </ol>
  );
}

function useHandSheet(onClose: () => void) {
  const [history] = useState(() => browserTabHistory(window));
  const over = useOverPage({
    tabHistory: history,
    from: document.activeElement as HTMLElement | null,
    onClose,
    show: (dialog) => {
      showDialog(dialog);
      dialog?.focus({ preventScroll: true });
    },
  });
  return { ...over, slide: useSlide(over.box, () => over.close()) };
}

function Sheet(
  props: HandProps & {
    readonly lines: readonly Line[];
    readonly moved: boolean;
    readonly more: boolean;
    readonly what: "lineup" | "team";
    /** The way to make the moves from here, and whether it is offered. */
    readonly set?: { readonly part: ComponentChildren; readonly offered: boolean } | undefined;
  },
): JSX.Element {
  const { go, lines, set } = props;
  const { box, close, slide } = useHandSheet(props.onClose);
  const site = siteName(go.platform);
  const finished = lines.every((l) => l.state !== "todo");
  const times = go.platform === "sleeper" ? CHECKS_MS : ONCE;
  const { looking, again } = useReturnChecks(times, finished, props.check);
  const [opened, setOpened] = useState(false);
  const words = handWords(lines, { ...props, looking, platform: go.platform });
  const canAsk = !finished && go.platform === "sleeper" && (opened || looking === "looked");
  return (
    <dialog
      ref={box}
      class="ots-card otl-sheet otl-hand"
      tabIndex={-1}
      aria-labelledby="otl-hand-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onClick={(e) => {
        if (e.target === box.current) close();
      }}
    >
      <style>{LEAGUE_SHEET_CSS + HAND_CSS}</style>
      <div class="otl-sheet-head" {...slide}>
        <span class="otl-sheet-grab" aria-hidden="true" />
        <h2 id="otl-hand-title">Set it on {site}</h2>
        <button type="button" class="otl-sheet-close" aria-label="Close" onClick={() => close()}>
          <Icon name="x" />
        </button>
      </div>
      <div class="otl-sheet-body">
        <Lines lines={lines} />
        <p class="otl-hand-words" role="status">
          {words}
        </p>
        {set?.part}
        <div class="otl-hand-buttons">
          <a
            class="ot-btn"
            data-kind={finished || set?.offered === true ? undefined : "primary"}
            href={platformLink(go.platform, go.leagueId) ?? ""}
            target="_blank"
            rel="noopener noreferrer"
            onClick={() => setOpened(true)}
          >
            Open {site}
          </a>
          {canAsk && (
            <button type="button" class="ot-btn" onClick={again}>
              Check again
            </button>
          )}
          <CopyText
            label="Copy the moves"
            name="The moves, ready to copy"
            text={lines.map((l, i) => `${i + 1}. ${l.text}`).join("\n")}
          />
        </div>
      </div>
    </dialog>
  );
}

/** The lineup's moves. What they are is fixed when the sheet opens, from `todo`: the lineup
 * without the moves marked done by hand. A move seen in `lineup` needs no mark. */
export function LineupHandOff(
  props: HandProps & {
    readonly lineup: LineupOut;
    readonly todo: LineupOut;
    readonly server: Server;
  },
): JSX.Element {
  const { lineup, go } = props;
  const [opening] = useState(() => ({ steps: planLineup(props.todo), before: seating(lineup) }));
  const done = useRef(new Set<string>()).current;
  const at = { lineup, before: opening.before, at: props.now() };
  const lines = lineupLines(opening.steps, go.platform, at, done);
  const listed = new Set(opening.steps.map((s) => s.player.playerId));
  const more = lineup.changes.some((c) => c.start !== null && !listed.has(c.start.playerId));
  const moved = seating(lineup) !== opening.before;
  const [offered, setOffered] = useState(false);
  // Off for this account, or no extension here and no ordering it from a phone: the sheet as
  // it was.
  const probe = useKnownProbe();
  const phone = probe?.espnPhone === true;
  const may = probe?.espnLineup === true && go.platform === "espn" && (phone || canAskExtension());
  const set = may
    ? {
        offered,
        part: (
          <EspnSetPart
            server={props.server}
            leagueId={go.leagueId}
            todo={props.todo}
            phone={phone}
            onOffer={setOffered}
            check={props.check}
          />
        ),
      }
    : undefined;
  return <Sheet {...props} lines={lines} moved={moved} more={more} what="lineup" set={set} />;
}

const teamOf = (advice: WaiverAdvice): string =>
  advice.roster
    .map((p) => p.playerId)
    .sort()
    .join();

/** The pickups, as they were listed when the sheet opened. */
export function PickupHandOff(
  props: HandProps & { readonly advice: WaiverAdvice; readonly moves: readonly Pickup[] },
): JSX.Element {
  const { advice, go } = props;
  const [opening] = useState(() => ({ moves: props.moves, before: teamOf(advice) }));
  const done = useRef(new Set<string>()).current;
  const lines = pickupLines(opening.moves, go.platform, advice, done);
  const moved = teamOf(advice) !== opening.before;
  return <Sheet {...props} lines={lines} moved={moved} more={false} what="team" />;
}
