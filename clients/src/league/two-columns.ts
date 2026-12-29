import { useEffect, useState } from "preact/hooks";

/** From this width the League tabs have a second column (lineup.styles.ts). */
const TWO_COLUMNS = "(min-width: 900px)";

const fits = (from: string): boolean =>
  typeof matchMedia === "function" && matchMedia(from).matches;

/** Whether the tab has its second column (or the window the width `from`), now and as the
 * window changes: for a card whose place in the page differs, so the keyboard's order stays
 * the one seen. */
export function useTwoColumns(from = TWO_COLUMNS): boolean {
  const [two, setTwo] = useState(() => fits(from));
  useEffect(() => {
    if (typeof matchMedia !== "function") return undefined;
    const query = matchMedia(from);
    const read = (): void => setTwo(query.matches);
    query.addEventListener("change", read);
    read();
    return () => query.removeEventListener("change", read);
  }, [from]);
  return two;
}

/** One column, on a phone or a tablet held upright: This week and Lineup say things once and
 * in fewer lines there. On a computer they keep their longer form. */
export const useShort = (): boolean => !useTwoColumns();
