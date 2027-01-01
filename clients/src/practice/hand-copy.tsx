/** A draft entered by hand, as this browser keeps it: the setup it was started with and
 * every pick (player ids, in order), so the draft can be started again from them if the
 * server forgets it. Never leaves the browser except to start the draft again. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { HandSale, PracticeSettings, PracticeState } from "./load";

export const PRACTICE_ID = /^practice-[0-9a-f]{32}$/;
const HAND_KEY = "ontheclock.practice.hand.v1";
const MAX_ID = 40;

export interface HandCopy {
  readonly draftId: string;
  readonly settings: PracticeSettings;
  readonly entered: readonly string[];
  /** An auction's sales, in order. */
  readonly sales?: readonly HandSale[];
  /** Every pick was in: nothing to start again. */
  readonly complete?: boolean;
}

function isSale(sale: unknown): boolean {
  if (typeof sale !== "object" || sale === null) return false;
  const { player, slot, price } = sale as Partial<HandSale>;
  return (
    typeof player === "string" &&
    player !== "" &&
    player.length <= MAX_ID &&
    Number.isInteger(slot) &&
    Number.isInteger(price)
  );
}

export function loadHandCopy(storage: TextStore): HandCopy | null {
  try {
    const raw: unknown = JSON.parse(storage.getItem(HAND_KEY) ?? "null");
    if (typeof raw !== "object" || raw === null) return null;
    const { draftId, settings, entered, sales, complete } = raw as Partial<HandCopy>;
    if (
      typeof draftId !== "string" ||
      !PRACTICE_ID.test(draftId) ||
      typeof settings !== "object" ||
      settings === null ||
      !Array.isArray(entered) ||
      !entered.every((id) => typeof id === "string" && id !== "" && id.length <= MAX_ID) ||
      (sales !== undefined && !(Array.isArray(sales) && sales.every(isSale)))
    ) {
      return null;
    }
    const auction = sales === undefined ? {} : { sales };
    return { draftId, settings, entered, ...auction, complete: complete === true };
  } catch {
    return null;
  }
}

export function saveHandCopy(storage: TextStore, copy: HandCopy | null): void {
  storage.setItem(HAND_KEY, copy === null ? "" : JSON.stringify(copy));
}

/** The setup and picks as the page shows the draft now. */
export function copyOf(draft: PracticeState, settings: PracticeSettings): HandCopy {
  const { picks: _picks, sales: _sales, ...setup } = settings;
  const sales = (draft.sales ?? []).map((sale) => ({
    player: sale.playerId,
    slot: sale.slot,
    price: sale.price,
  }));
  return {
    draftId: draft.draftId,
    settings: setup,
    entered: draft.entered,
    ...(draft.auction === null ? {} : { sales }),
    complete: draft.complete,
  };
}

/** How many picks, or sales, the copy holds. */
export function kept(copy: HandCopy): number {
  return copy.sales?.length ?? copy.entered.length;
}

/** What to start with to get the copy's board back. */
export function again(copy: HandCopy): PracticeSettings {
  return copy.sales === undefined
    ? { ...copy.settings, picks: copy.entered }
    : { ...copy.settings, sales: copy.sales };
}

/** Shown when the server no longer has a by-hand draft this browser kept the picks of (or
 * when one is left over): start it again from the picks, or drop them after a question. */
export function RestartOffer(props: {
  readonly copy: HandCopy;
  readonly problem: string | null;
  readonly onRestart: (copy: HandCopy) => void;
  readonly onDrop: () => void;
}): JSX.Element {
  const [asking, setAsking] = useState(false);
  const n = kept(props.copy);
  const one = props.copy.sales === undefined ? "pick" : "sale";
  const picks = `${n} ${n === 1 ? one : `${one}s`}`;
  return (
    <div class="otp-restart" role="status">
      <p>This browser kept your {picks} of a draft you entered by hand.</p>
      <button type="button" onClick={() => props.onRestart(props.copy)}>
        Start again from your {picks}
      </button>
      {asking ? (
        <div class="otp-confirm" role="group" aria-label="Drop the picks">
          <span>Drop your {picks} for good?</span>
          <button type="button" onClick={props.onDrop}>
            Yes, drop them
          </button>
          <button type="button" onClick={() => setAsking(false)}>
            Keep them
          </button>
        </div>
      ) : (
        <button type="button" class="otp-quiet" onClick={() => setAsking(true)}>
          {`Drop these ${one}s`}
        </button>
      )}
      {props.problem === null ? null : (
        <div class="otd-problem" role="alert">
          {props.problem}
        </div>
      )}
    </div>
  );
}
