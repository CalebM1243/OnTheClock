/** A lineup slot's name where there is little room: "SUPER FLEX" would break over lines or run
 * into the figures beside it. */
import type { JSX } from "preact";

/** Slots with a long name, as fantasy sites shorten them. */
const SHORT_SLOT: Readonly<Record<string, string>> = {
  SUPER_FLEX: "SFLX",
  WRRB_FLEX: "W/R",
  REC_FLEX: "W/T",
  IDP_FLEX: "IDP",
};

export function SlotName(props: { readonly slot: string }): JSX.Element {
  const name = props.slot.replace("_", " ");
  const short = SHORT_SLOT[props.slot];
  if (short === undefined) return <>{name}</>;
  return (
    <>
      <span aria-hidden="true">{short}</span>
      <span class="ot-sr">{name}</span>
    </>
  );
}
