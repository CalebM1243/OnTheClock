/**
 * What every League tab shows while its first answer is on the way. Some pages take
 * 10 to 15 seconds the first time (Sleeper limits how fast a league can be read), so
 * after a few seconds the line says so, instead of looking stuck. Announced politely
 * to screen readers.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

export const SLOW_AFTER_MS = 3000;
export const SLOW_TEXT = "The first look can take about 15 seconds.";

export function Loading(props: { readonly children: string }): JSX.Element {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS);
    return () => clearTimeout(timer);
  }, []);
  return (
    <p class="ots-status" role="status">
      {props.children}
      {slow && <span class="otl-slow"> {SLOW_TEXT}</span>}
    </p>
  );
}
