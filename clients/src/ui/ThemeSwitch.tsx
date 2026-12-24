/**
 * The colour switch: three radio buttons, "Same as device", "Light" and "Dark", with
 * the look of the other segmented controls. It needs no account and changes the page at
 * once (src/site/theme.ts). Two copies sit on a page (the menu on a phone, the footer on
 * a computer), only one of them shown, and they follow each other.
 */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { applyChoice, currentChoice, onChoice, setChoice, THEME_CHOICES } from "../site/theme";

export function ThemeSwitch({ idPrefix }: { readonly idPrefix: string }): JSX.Element {
  const [choice, setLocal] = useState(currentChoice());
  useEffect(() => {
    // The phone's top bar follows the saved choice from the first draw on.
    applyChoice(currentChoice());
    return onChoice(setLocal);
  }, []);
  return (
    <fieldset class="ot-theme" role="radiogroup">
      <legend>Colors</legend>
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
    </fieldset>
  );
}

/** Styles for the switch; added to the menu's own (SITE_NAV_CSS). The radios are hidden
 * visually but stay in the tab order, and the chosen label has the filled look. */
export const THEME_SWITCH_CSS = `
.ot-theme { display: inline-flex; flex-wrap: wrap; align-items: center; gap: var(--ot-space-1, 4px) var(--ot-space-2, 8px); margin: 0; padding: 0; border: 0; min-width: 0; }
.ot-theme legend { float: left; padding: 0; margin-right: var(--ot-space-2, 8px); font-size: 14px; color: var(--ot-muted); }
.ot-theme-opt { position: relative; display: inline-flex; }
.ot-theme-opt input { position: absolute; inset: 0; width: 100%; height: 100%; margin: 0; opacity: 0; cursor: pointer; }
.ot-theme-opt span { display: inline-flex; align-items: center; justify-content: center; min-height: 44px; min-width: 44px; padding: 0 12px; box-sizing: border-box; border-radius: var(--ot-radius-pill, 999px); border: 1px solid var(--ot-line); color: var(--ot-text-2); font-size: 14px; font-weight: 600; white-space: nowrap; }
.ot-theme-opt input:checked + span { background: var(--ot-raised); border-color: var(--ot-text-2); color: var(--ot-text); }
.ot-theme-opt input:focus-visible + span { outline: 2px solid var(--ot-focus); outline-offset: 2px; }
.ot-theme-menu { display: none; }
.ot-theme-foot { display: flex; justify-content: center; width: 100%; margin-bottom: var(--ot-space-2, 8px); }
@media (max-width: 720px) {
  .ot-theme-menu { display: block; padding: var(--ot-space-3, 12px) 12px 0; }
  .ot-theme-foot { display: none; }
}
@media print { .ot-theme-menu, .ot-theme-foot { display: none; } }
`;
