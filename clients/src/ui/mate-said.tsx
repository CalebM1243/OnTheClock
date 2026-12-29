/** What the person wrote on a leaguemate (#3047), beside the team in a draft: one line, by
 * team. Empty in a draft room's own panel. Handed round here and not in the view, so nothing
 * made from the view (the big screen, the kept record, a shared picture) can hold it. */
import { createContext, type ComponentType, type JSX } from "preact";
import { useContext } from "preact/hooks";

import type { PanelView } from "../core/view";

export const MateSaidContext = createContext<ReadonlyMap<string, string>>(new Map());

export function MateSaid({ managerId }: { readonly managerId: string }): JSX.Element | null {
  const said = useContext(MateSaidContext).get(managerId);
  if (said === undefined) return null;
  return (
    <p class="otc-mate-said">
      <b>Your note</b> {said}
    </p>
  );
}

/** What the website's draft page says with the advice about the teams that pick first. */
export const WithAdvice = createContext<ComponentType<{ readonly view: PanelView }> | null>(null);
