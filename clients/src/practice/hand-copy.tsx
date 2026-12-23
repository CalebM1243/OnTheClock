/** A draft entered by hand, as this browser keeps it: the setup it was started with and
 * every pick (player ids, in order), so the draft can be started again from them if the
 * server forgets it. Never leaves the browser except to start the draft again. */
import type { JSX } from "preact";

import type { TextStore } from "../dashboard/remembered";
import type { PracticeSettings, PracticeState } from "./load";

export const PRACTICE_ID = /^practice-[0-9a-f]{32}$/;
const HAND_KEY = "ontheclock.practice.hand.v1";
const MAX_ID = 40;

export interface HandCopy {
  readonly draftId: string;
  readonly settings: PracticeSettings;
  readonly entered: readonly string[];
}

export function loadHandCopy(storage: TextStore): HandCopy | null {
  try {
    const raw: unknown = JSON.parse(storage.getItem(HAND_KEY) ?? "null");
    if (typeof raw !== "object" || raw === null) return null;
    const { draftId, settings, entered } = raw as Partial<HandCopy>;
    if (
      typeof draftId !== "string" ||
      !PRACTICE_ID.test(draftId) ||
      typeof settings !== "object" ||
      settings === null ||
      !Array.isArray(entered) ||
      !entered.every((id) => typeof id === "string" && id !== "" && id.length <= MAX_ID)
    ) {
      return null;
    }
    return { draftId, settings, entered };
  } catch {
    return null;
  }
}

export function saveHandCopy(storage: TextStore, copy: HandCopy | null): void {
  storage.setItem(HAND_KEY, copy === null ? "" : JSON.stringify(copy));
}

/** The setup and picks as the page shows the draft now. */
export function copyOf(draft: PracticeState, settings: PracticeSettings): HandCopy {
  const { picks: _picks, ...setup } = settings;
  return { draftId: draft.draftId, settings: setup, entered: draft.entered };
}

/** Shown when the server no longer has a by-hand draft this browser kept the picks of. */
export function RestartOffer(props: {
  readonly copy: HandCopy;
  readonly problem: string | null;
  readonly onRestart: (copy: HandCopy) => void;
}): JSX.Element {
  const n = props.copy.entered.length;
  const picks = `${n} ${n === 1 ? "pick" : "picks"}`;
  return (
    <div class="otp-restart" role="status">
      <p>The server no longer has your draft. This browser kept your {picks}.</p>
      <button type="button" onClick={() => props.onRestart(props.copy)}>
        Start again from your {picks}
      </button>
      {props.problem === null ? null : (
        <div class="otd-problem" role="alert">
          {props.problem}
        </div>
      )}
    </div>
  );
}
