/**
 * The colour switch: three radio buttons, "Same as device", "Light" and "Dark", with
 * the look of the other segmented controls. It needs no account and changes the page at
 * once (src/site/theme.ts). Two copies sit on a page (the menu on a phone, the footer on
 * a computer), only one of them shown, and they follow each other.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { ThemeChoice } from "../site/theme";
import { applyChoice, currentChoice, onChoice, setChoice, THEME_CHOICES } from "../site/theme";

export function ThemeSwitch({ idPrefix }: { readonly idPrefix: string }): JSX.Element {
  const [choice, setLocal] = useState(currentChoice());
  useEffect(() => {
    // The phone's top bar follows the saved choice from the first draw on.
    applyChoice(currentChoice());
    return onChoice(setLocal);
  }, []);
  return (
    <div class="ot-theme" role="radiogroup" aria-labelledby={`${idPrefix}-colors-label`}>
      <span class="ot-theme-label" id={`${idPrefix}-colors-label`}>
        Colors
      </span>
      {THEME_CHOICES.map((option) => (
        <label key={option.value} class="ot-theme-opt">
          <input
            type="radio"
            name={`${idPrefix}-colors`}
            value={option.value}
            checked={choice === option.value}
            onChange={() => setChoice(option.value)}
          />
          <span>{option.label}</span>
        </label>
      ))}
    </div>
  );
}

/** The colors the page shows now: the choice, or the device's when it is "Same as device". */
function shownMode(choice: ThemeChoice): "light" | "dark" {
  if (choice !== "device") return choice;
  const light =
    typeof matchMedia === "function" && matchMedia("(prefers-color-scheme: light)").matches;
  return light ? "light" : "dark";
}

/** A small sun or moon button for the top bar on wide screens: one press shows the other
 * set (and keeps it). The full three-way switch stays in the footer. */
export function ThemeToggle(): JSX.Element {
  const [choice, setLocal] = useState(currentChoice());
  useEffect(() => onChoice(setLocal), []);
  const mode = shownMode(choice);
  const next = mode === "dark" ? "light" : "dark";
  return (
    <button
      type="button"
      class="ot-theme-toggle"
      aria-label={`Switch to ${next} colors`}
      title={`Switch to ${next} colors`}
      onClick={() => setChoice(next)}
    >
      <svg
        viewBox="0 0 24 24"
        width="20"
        height="20"
        aria-hidden="true"
        fill="none"
        stroke="currentColor"
        stroke-width="2"
        stroke-linecap="round"
        stroke-linejoin="round"
      >
        {mode === "dark" ? (
          <>
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </>
        ) : (
          <path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8z" />
        )}
      </svg>
    </button>
  );
}

/** Styles for the switch; added to the menu's own (SITE_NAV_CSS). The radios are hidden
 * visually but stay in the tab order, and the chosen label has the filled look. */
export const THEME_SWITCH_CSS = `
.ot-theme { display: inline-flex; flex-wrap: wrap; align-items: center; justify-content: center; gap: var(--ot-space-3, 12px); min-width: 0; }
.ot-theme-label { font-size: var(--ot-text-sm); color: var(--ot-muted); }
.ot-theme-opt { position: relative; display: inline-flex; }
.ot-theme-opt input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.ot-theme-opt span { display: inline-flex; align-items: center; justify-content: center; min-height: 44px; min-width: 44px; padding: 0 12px; box-sizing: border-box; border-radius: var(--ot-radius-pill, 999px); border: 1px solid var(--ot-line); color: var(--ot-text-2); font-size: var(--ot-text-sm); font-weight: 600; white-space: nowrap; }
.ot-theme-opt input:checked + span { background: var(--ot-raised); border-color: var(--ot-text-2); color: var(--ot-text); }
.ot-theme-opt input:focus-visible + span { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ot-theme-toggle { display: inline-flex; align-items: center; justify-content: center; width: 40px; height: 40px; margin-left: var(--ot-space-1, 4px); padding: 0; border: 0; border-radius: var(--ot-radius-md); background: transparent; color: var(--ot-text-2); cursor: pointer; }
.ot-theme-toggle:hover { color: var(--ot-text); background: var(--ot-raised); }
.ot-theme-toggle:focus-visible { outline: 2px solid var(--ot-focus); outline-offset: -2px; }
.ot-theme-menu { display: none; }
.ot-theme-foot { display: flex; justify-content: center; width: 100%; margin-bottom: var(--ot-space-3, 12px); }
@media (max-width: 720px) {
  .ot-theme-menu { display: block; margin-top: var(--ot-space-2, 8px); padding: var(--ot-space-3, 12px) 12px var(--ot-space-1, 4px); border-top: 1px solid var(--ot-line); }
  .ot-theme-menu .ot-theme { display: flex; justify-content: flex-start; }
  .ot-theme-menu .ot-theme-label { flex-basis: 100%; }
  .ot-theme-foot { display: none; }
  .ot-theme-toggle { display: none; }
}
@media (forced-colors: active) { .ot-theme-opt input:checked + span { background: Highlight; color: HighlightText; forced-color-adjust: none; } }
@media print { .ot-theme-menu, .ot-theme-foot, .ot-theme-toggle { display: none; } }
`;
