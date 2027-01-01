/** The four lists side by side (issue #2602): from what width, and what they are called. */
import { useEffect, useState } from "preact/hooks";

/** Below this four columns would be too narrow to read. */
export const WIDE = "(min-width: 1200px)";

export const FOUR = [
  ["QB", "Quarterbacks"],
  ["RB", "Running backs"],
  ["WR", "Wide receivers"],
  ["TE", "Tight ends"],
] as const;

/** Whether the window has room for them, following it as it is resized. */
export function useWide(from: string = WIDE): boolean {
  const query = typeof matchMedia === "function" ? matchMedia(from) : null;
  const [wide, setWide] = useState(query?.matches === true);
  useEffect(() => {
    if (query === null) return;
    const follow = (): void => setWide(query.matches);
    query.addEventListener("change", follow);
    return () => query.removeEventListener("change", follow);
  }, []);
  return wide;
}
