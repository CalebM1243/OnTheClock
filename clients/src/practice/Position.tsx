import type { JSX } from "preact";

/** A player's position in its own color, as the first word under his name. */
export function Position({ position }: { readonly position: string | null }): JSX.Element {
  return (
    <span class="op-pos" data-pos={position ?? ""}>
      {position ?? "?"}
    </span>
  );
}
