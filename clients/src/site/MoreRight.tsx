/** A table that may go on to the right: a soft edge says so, and goes at the end (#2266). */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

/** Whether there is more to the right of what is on screen (a pixel of rounding aside). */
export const moreRight = (box: {
  readonly scrollLeft: number;
  readonly clientWidth: number;
  readonly scrollWidth: number;
}): boolean => box.scrollWidth - box.clientWidth - box.scrollLeft > 1;

export function MoreRight(props: {
  /** The class of the box that scrolls. */
  readonly scroll: string;
  /** What a screen reader calls the box. */
  readonly label: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  const box = useRef<HTMLDivElement>(null);
  const [more, setMore] = useState(false);
  const look = (): void => {
    if (box.current !== null) setMore(moreRight(box.current));
  };
  // After every draw: new rows or another week can change the width.
  useEffect(look);
  useEffect(() => {
    globalThis.addEventListener("resize", look);
    return () => globalThis.removeEventListener("resize", look);
  }, []);
  return (
    <div class="ot-wide" data-more={more}>
      <div
        class={props.scroll}
        ref={box}
        onScroll={look}
        role="region"
        aria-label={props.label}
        tabIndex={0}
      >
        {props.children}
      </div>
    </div>
  );
}
