import { useEffect, useState } from "preact/hooks";

/** From this width the League tabs have a second column (lineup.styles.ts). */
const TWO_COLUMNS = "(min-width: 900px)";

const fits = (): boolean => typeof matchMedia === "function" && matchMedia(TWO_COLUMNS).matches;

/** Whether the tab has its second column, now and as the window changes: for a card whose
 * place in the page differs, so the keyboard's order stays the one seen. */
export function useTwoColumns(): boolean {
  const [two, setTwo] = useState(fits);
  useEffect(() => {
    if (typeof matchMedia !== "function") return undefined;
    const query = matchMedia(TWO_COLUMNS);
    const read = (): void => setTwo(query.matches);
    query.addEventListener("change", read);
    read();
    return () => query.removeEventListener("change", read);
  }, []);
  return two;
}
