/** "Likely picks" on the person's own board: the switch over it, what its open squares say,
 * and what a tap on one opens. Never on the TV board or in the shared picture. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { AvailabilityReport, DraftSnapshot } from "../core/api.gen";
import { percent } from "../core/format";
import { teamChoices } from "../core/view";
import type { PlanServer } from "../board/plan/load";
import { draftKey } from "../board/plan/model";
import { usePlan } from "../board/plan/use-plan";
import { loadSetup } from "../site/league-setup";
import type { Guess } from "../ui/DraftBoard";
import { isNarrowScreen } from "../ui/narrow";
import type { TextStore } from "./remembered";
import { openSquares, squareKey, type Square } from "./open-squares";
import { LIKELY_CSS } from "./likely-picks.styles";

/** "off" once the person has turned the guesses off on this device. */
export const LIKELY_KEY = "ontheclock.likely-picks";

/** What the board's tab has for the guesses. */
export interface Guessing {
  readonly report: AvailabilityReport | null;
  readonly server: PlanServer;
  readonly storage: TextStore;
}

/** What the grid takes of them. */
export interface Guesses {
  readonly guess?: ((round: number, column: number) => Guess | undefined) | undefined;
  readonly onGuess?: ((round: number, column: number) => void) | undefined;
}

/** A team's picks so far, in a line. */
function has(snapshot: DraftSnapshot, managerId: string): string {
  const entries = snapshot.teams.find((team) => team.managerId === managerId)?.entries ?? [];
  if (entries.length === 0) return "No players yet.";
  const one = entries.map((e) => `${e.player.position ?? "?"} ${e.player.name}`);
  return `Has: ${one.join(", ")}.`;
}

function teamOf(snapshot: DraftSnapshot, managerId: string): string {
  const slots = Object.entries(snapshot.context.slotToManagerId);
  const slot = Number(slots.find(([, manager]) => manager === managerId)?.[0]);
  return teamChoices(snapshot).find((team) => team.slot === slot)?.name ?? "Another team";
}

function Opened(props: {
  readonly snapshot: DraftSnapshot;
  readonly square: Square;
  readonly onClose: () => void;
}): JSX.Element {
  const { snapshot, square } = props;
  return (
    <section class="otp-likely-card" aria-label="Likely pick" aria-live="polite">
      <h2>
        Pick {square.pickNo}: {teamOf(snapshot, square.managerId)}
      </h2>
      <button type="button" onClick={props.onClose}>
        Close
      </button>
      <ol>
        {square.likely.map((p) => (
          <li key={p.playerId}>
            {p.name} ({p.position ?? "?"}) {percent(p.probability)}
          </li>
        ))}
      </ol>
      <p>{has(snapshot, square.managerId)}</p>
      <p>Each square counts by itself, so one player can be likely in two.</p>
    </section>
  );
}

export function LikelyPicks(
  props: Guessing & {
    readonly snapshot: DraftSnapshot;
    readonly slot: number | null;
    readonly draw: (guesses: Guesses) => JSX.Element;
  },
): JSX.Element {
  const { snapshot, slot, report, server, storage, draw } = props;
  const [on, setOn] = useState(() => storage.getItem(LIKELY_KEY) !== "off");
  const [opened, setOpened] = useState<string | null>(null);
  const plan = usePlan(server, draftKey(snapshot.context, loadSetup(storage).source));
  const { settings } = snapshot.context;
  if (settings.draftType === "auction" || snapshot.status === "complete") return draw({});
  const squares = on ? openSquares(snapshot, slot, report, plan.rounds ?? []) : null;
  // A square that has had its pick, or lost its guess, closes by itself.
  const square = opened === null ? undefined : squares?.get(opened);
  const toggle = (): void => {
    storage.setItem(LIKELY_KEY, on ? "off" : "on");
    setOn(!on);
  };
  // On a phone it stands under the board, which is short of height there.
  const narrow = isNarrowScreen();
  const control = (
    <label class="otp-likely-switch">
      <input type="checkbox" checked={on} onChange={toggle} />
      Likely picks
    </label>
  );
  return (
    <>
      <style>{LIKELY_CSS}</style>
      {narrow ? null : control}
      {square === undefined || square.kind !== "likely" ? null : (
        <Opened snapshot={snapshot} square={square} onClose={() => setOpened(null)} />
      )}
      {draw({
        guess: (round, column) => squares?.get(squareKey(round, column)),
        onGuess: (round, column) => {
          const key = squareKey(round, column);
          setOpened(opened === key ? null : key);
        },
      })}
      {narrow ? control : null}
    </>
  );
}
