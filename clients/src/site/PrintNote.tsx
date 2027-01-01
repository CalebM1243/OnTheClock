/** Under a Print button, only in an iPhone's home screen app: before iOS 27.3 (one report)
 * `window.print()` opens nothing there, and says nothing. Safari prints. */
import type { JSX } from "preact";

import { onIphoneHomeScreen } from "../share/hand-over";

export const PRINT_NOTE =
  "Nothing happens? Some iPhones can't print from the Home Screen. Open Handcuff in Safari to print.";

export function PrintNote({ class: name }: { readonly class?: string }): JSX.Element | null {
  return onIphoneHomeScreen() ? <p class={name}>{PRINT_NOTE}</p> : null;
}
