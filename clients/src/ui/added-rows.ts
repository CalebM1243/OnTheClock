/** "Show more" and "Show all": the rows appear above the button, so a person on a keyboard or
 * a screen reader is taken to the first new one instead of being left below them all. */
import { useLayoutEffect, useRef } from "preact/hooks";

/** Call the returned function in the button's click, before the new rows are drawn: with the
 * button (its list or table stands just before it) and how many rows are there now. */
export function useAddedRows(shown: number): (button: Element, from: number) => void {
  const added = useRef<{ list: Element | null; from: number } | null>(null);
  useLayoutEffect(() => {
    const wanted = added.current;
    if (wanted === null) return;
    added.current = null;
    const rows = wanted.list?.querySelectorAll<HTMLElement>(
      // Rows in one list or table, or in a list under each of several headings.
      ":scope > li, :scope > tbody > tr, :scope > section > ol > li",
    );
    const first = rows?.[wanted.from];
    if (first === undefined) return;
    first.tabIndex = -1;
    first.focus();
  }, [shown]);
  return (button, from) => {
    added.current = { list: button.previousElementSibling, from };
  };
}
