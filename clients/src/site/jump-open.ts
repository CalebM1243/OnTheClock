/**
 * The way into site search (site/Jump.tsx) from every page: Ctrl or Cmd with K, or "/"
 * when nothing is being typed. The box's own code is asked for the first time it is wanted.
 */

import type { Opened } from "./lately";

/** Opens the box. A script that doesn't arrive (no signal) leaves the page as it was. With
 * `pick` the box lists players only, and the one chosen is handed over once it has closed. */
export function openJump(pick?: (player: Opened) => void): void {
  void import("./Jump").then(
    (part) => part.showJump(document, pick),
    () => undefined,
  );
}

const TYPING = "input, textarea, select, [contenteditable]";

/** Whether this key press asks for search. */
export function asksForJump(event: KeyboardEvent): boolean {
  if (event.key.toLowerCase() === "k") return (event.ctrlKey || event.metaKey) && !event.altKey;
  if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey) return false;
  const on = event.target;
  return !(on instanceof Element && on.closest(TYPING) !== null);
}

/** Listens on the page for the keys; returns the way to stop. */
export function watchJumpKeys(page: Window = window): () => void {
  const onKey = (event: KeyboardEvent): void => {
    if (!asksForJump(event)) return;
    event.preventDefault();
    openJump();
  };
  page.addEventListener("keydown", onKey);
  return () => page.removeEventListener("keydown", onKey);
}
