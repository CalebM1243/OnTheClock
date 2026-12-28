/**
 * A page's short explanation, over the page: from the bottom of a phone, at the side of a
 * computer. Each page's words are in a `help.json` beside its code (the League page's in
 * league/help/, by tab), at most 90 words; tests/page-help.test.tsx holds every page to that.
 */
import { render, type JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { HELP_LABEL } from "./help-button";
import { leave, SHEET_MOTION } from "../ui/leave";

export interface Help {
  /** The page's name and address, for the guide's list of all pages. */
  readonly name: string;
  readonly href: string;
  readonly answers: string;
  readonly read: string;
  readonly source: string;
  readonly limits: string;
}

export const HELP_PARTS: readonly (readonly [keyof Help, string])[] = [
  ["answers", "What this answers"],
  ["read", "How to read it"],
  ["source", "Where the numbers come from"],
  ["limits", "What it doesn't say"],
];

export const HELP_FILES = import.meta.glob<Help>(["../*/help.json", "../league/help/*.json"], {
  import: "default",
});

/** "../board/help.json" is "board"; "../league/help/odds.json" is "league/odds". */
export function helpKey(path: string): string {
  return path
    .replace(/^\.\.\//, "")
    .replace(/(\/help\.json|\.json)$/, "")
    .replace("/help/", "/");
}

export function loadHelp(key: string): Promise<Help> | null {
  const found = Object.entries(HELP_FILES).find(([path]) => helpKey(path) === key);
  return found === undefined ? null : found[1]();
}

export const HELP_CSS = `
${SHEET_MOTION}
.ot-helpsheet { box-sizing: border-box; width: 100%; max-width: none; max-height: 85dvh; margin: auto 0 0; padding: var(--ot-space-4) var(--ot-space-4) calc(var(--ot-space-4) + env(safe-area-inset-bottom, 0px)); border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg, 16px) var(--ot-radius-lg, 16px) 0 0; background: var(--ot-surface); color: var(--ot-text); overflow-y: auto; }
.ot-helpsheet[open] { animation: ot-sheet-in 200ms cubic-bezier(.2,.8,.2,1); }
.ot-helpsheet::backdrop { background: rgb(0 0 0 / 0.5); animation: ot-in 200ms ease-out; }
.ot-helpsheet[data-leaving] { animation: ot-sheet-out 150ms ease-in forwards; }
@media (min-width: 721px) {
  .ot-helpsheet { width: 380px; height: 100dvh; max-height: none; margin: 0 0 0 auto; border-radius: 0; }
  .ot-helpsheet[open] { animation-name: ot-side-in; }
  .ot-helpsheet[data-leaving] { animation-name: ot-side-out; }
}
.ot-helpsheet header { display: flex; align-items: center; justify-content: space-between; gap: var(--ot-space-3); }
.ot-helpsheet h2 { margin: 0; font: 700 var(--ot-text-lg)/1.2 var(--ot-font-head); }
.ot-helpsheet h3 { margin: var(--ot-space-3) 0 var(--ot-space-1); color: var(--ot-muted); font-size: var(--ot-text-sm); }
.ot-helpsheet p { margin: 0; }
.ot-helpsheet button { min-width: 44px; min-height: 44px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text); font: inherit; cursor: pointer; }
@media (prefers-reduced-motion: reduce) { .ot-helpsheet, .ot-helpsheet::backdrop { animation: none !important; } }
@media print { .ot-helpsheet { display: none !important; } }
`;

export function Sheet(props: { readonly help: Help; readonly onGone: () => void }): JSX.Element {
  const box = useRef<HTMLDialogElement>(null);
  const [gone] = useState(() => props.onGone);
  const close = (): void => leave(box.current, gone);
  useEffect(() => {
    if (box.current?.open === false) box.current.showModal();
  }, []);
  return (
    <dialog
      ref={box}
      class="ot-helpsheet"
      aria-labelledby="ot-help-title"
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClick={(event) => {
        if (event.target === box.current) close();
      }}
    >
      <style>{HELP_CSS}</style>
      <header>
        <h2 id="ot-help-title">{HELP_LABEL}</h2>
        <button type="button" onClick={close}>
          Close
        </button>
      </header>
      {HELP_PARTS.map(([part, name]) => (
        <section key={part}>
          <h3>{name}</h3>
          <p>{props.help[part]}</p>
        </section>
      ))}
    </dialog>
  );
}

/** Opens a page's help; focus goes back to where it was. */
export async function showHelp(key: string, doc: Document = document): Promise<void> {
  const back = doc.activeElement instanceof HTMLElement ? doc.activeElement : null;
  const help = await loadHelp(key);
  if (help === null || doc.querySelector(".ot-helpsheet") !== null) return;
  const host = doc.createElement("div");
  doc.body.append(host);
  const gone = (): void => {
    render(null, host);
    host.remove();
    back?.focus();
  };
  render(<Sheet help={help} onGone={gone} />, host);
}
