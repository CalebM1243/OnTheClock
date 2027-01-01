/**
 * The list of what is left, on a Draft page with no draft card of its own. The code that
 * works it out loads after the page is up, so the page the person lands on is no heavier.
 */
import type { ComponentProps, JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SavedList } from "./LeftToDo";

const part = () => import("./LeftToDo");

let here: typeof SavedList | null = null;

/** Fetches the list's code while the page is still reading, so the list comes with the form
 * and doesn't push it down after. */
export function savedListSoon(): void {
  part().then(
    (got) => (here = got.SavedList),
    () => undefined, // asked again by the list itself
  );
}

export function SavedListLater(props: ComponentProps<typeof SavedList>): JSX.Element | null {
  const [List, setList] = useState(() => here);
  useEffect(() => {
    let live = true;
    void part().then(
      (got) => live && setList(() => got.SavedList),
      () => undefined, // a script that can't load: no list, the page works without it
    );
    return () => {
      live = false;
    };
  }, []);
  return List === null ? null : <List {...props} />;
}
