import { useEffect, useState } from "preact/hooks";

/** From this width This week and Lineup have a second column (their styles). */
const TWO_COLUMNS = "(min-width: 900px)";

const wide = (): boolean => typeof matchMedia === "function" && matchMedia(TWO_COLUMNS).matches;

/** One column, on a phone or a tablet held upright, now and as the window changes: This week
 * and Lineup say things once and in fewer lines there. On a computer they keep their longer
 * form. */
export function useShort(): boolean {
  const [two, setTwo] = useState(wide);
  useEffect(() => {
    if (typeof matchMedia !== "function") return undefined;
    const query = matchMedia(TWO_COLUMNS);
    const read = (): void => setTwo(query.matches);
    query.addEventListener("change", read);
    read();
    return () => query.removeEventListener("change", read);
  }, []);
  return !two;
}
