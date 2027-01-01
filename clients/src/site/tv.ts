/** What a view made for a TV needs: the big screen draft board and Sunday's scores. */
import { useEffect, useState } from "preact/hooks";

/** True after `ms` without the pointer, a touch or a key: the buttons and the pointer go. */
export function useIdle(ms: number): boolean {
  const [idle, setIdle] = useState(false);
  useEffect(() => {
    let timer = setTimeout(() => setIdle(true), ms);
    const moved = (): void => {
      clearTimeout(timer);
      setIdle(false);
      timer = setTimeout(() => setIdle(true), ms);
    };
    const events = ["pointermove", "pointerdown", "keydown"] as const;
    for (const name of events) window.addEventListener(name, moved);
    return () => {
      clearTimeout(timer);
      for (const name of events) window.removeEventListener(name, moved);
    };
  }, [ms]);
  return idle;
}

export function useWindowSize(): { readonly width: number; readonly height: number } {
  const read = () => ({ width: window.innerWidth, height: window.innerHeight });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const changed = () => setSize(read());
    window.addEventListener("resize", changed);
    return () => window.removeEventListener("resize", changed);
  }, []);
  return size;
}
