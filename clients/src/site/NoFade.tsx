import type { JSX } from "preact";

/** A page with a running draft is not faded into or out of: nothing may delay the clock
 * (#1503). Coming after the rule in the page's head, this one wins. */
export function NoFade(): JSX.Element {
  return <style>{"@view-transition { navigation: none; }"}</style>;
}
