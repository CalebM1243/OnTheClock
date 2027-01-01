/** The injury tag beside a player's name. Hover shows what it means; a tap (there is
 * no hover on a phone) opens the same words under the name. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { InjuryView } from "../core/injury";

export function InjuryTag(props: {
  readonly injury?: InjuryView | null | undefined;
}): JSX.Element | null {
  const [open, setOpen] = useState(false);
  const injury = props.injury;
  if (!injury) return null;
  return (
    <>
      <button
        type="button"
        class="otc-injury op-injury"
        data-quiet={injury.quiet ? "true" : "false"}
        title={injury.detail}
        aria-expanded={open ? "true" : "false"}
        onClick={() => setOpen(!open)}
      >
        <span aria-hidden="true">{injury.tag}</span>
        <span class="otc-sr">{`, ${injury.words}`}</span>
      </button>
      {open ? <span class="otc-injury-detail">{injury.detail}</span> : null}
    </>
  );
}
