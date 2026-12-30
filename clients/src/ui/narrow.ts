import { panelWindow } from "../core/panel-window";

/** A phone-width screen. */
export function isNarrowScreen(): boolean {
  const at = panelWindow();
  return typeof at.matchMedia === "function" && at.matchMedia("(max-width: 600px)").matches;
}
