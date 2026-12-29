/** A lineup slot's name where there is little room: "SUPER FLEX" would break over lines or run
 * into the figures beside it. */
import type { JSX } from "preact";

import { seatName } from "./cover";

/** Slots with a long name, as fantasy sites shorten them. */
const SHORT_SLOT: Readonly<Record<string, string>> = {
  SUPER_FLEX: "SFLX",
  WRRB_FLEX: "W/R",
  REC_FLEX: "W/T",
  IDP_FLEX: "IDP",
};

/** The same short name as one piece of text, for a picture. */
export const shortSlot = (slot: string): string => SHORT_SLOT[slot] ?? seatName(slot);

export function SlotName(props: { readonly slot: string }): JSX.Element {
  const name = seatName(props.slot);
  const short = SHORT_SLOT[props.slot];
  if (short === undefined) return <>{name}</>;
  return (
    <>
      <span aria-hidden="true">{short}</span>
      <span class="ot-sr">{name}</span>
    </>
  );
}
