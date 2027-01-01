/** A list cut to its first rows, with a button for the rest (nothing stays hidden). */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { useAddedRows } from "../ui/added-rows";

const FIRST = 8;
/** A button that hides one or two rows takes as much room as it saves. */
const WORTH_HIDING = 3;

export function ShowAll<T>(props: {
  readonly items: readonly T[];
  readonly what: string;
  /** How many rows stand there before the button: 8 unless the page says so. */
  readonly first?: number;
  /** What the first rows are, said on the button that folds the list again. */
  readonly kept?: "top" | "newest";
  readonly children: (shown: readonly T[]) => JSX.Element;
}): JSX.Element {
  const { items, what, first = FIRST, kept = "top", children } = props;
  const [all, setAll] = useState(false);
  const cut = items.length >= first + WORTH_HIDING;
  const shown = all || !cut ? items : items.slice(0, first);
  const goToAdded = useAddedRows(shown.length);
  return (
    <>
      {children(shown)}
      {cut && (
        <button
          type="button"
          class="otl-refresh otl-show-all"
          aria-expanded={all}
          onClick={(event) => {
            if (!all) goToAdded(event.currentTarget, first);
            setAll(!all);
          }}
        >
          {all ? `Show the ${kept} ${first} ${what}` : `Show all ${items.length} ${what}`}
        </button>
      )}
    </>
  );
}
