/**
 * The advice tab once the person has drafted their whole team: the starters by spot and
 * the bench, with the same rows as "My team", and when the grade comes.
 */
import type { ComponentChildren, JSX } from "preact";

import type { MyTeamView } from "../core/view";
import { Roster } from "./MyTeam";

export function YourTeam(props: {
  readonly me: MyTeamView;
  readonly line: string | null;
  readonly picker: ComponentChildren;
}): JSX.Element {
  return (
    <section class="otc-yours" aria-labelledby="otc-yours-title">
      <h2 class="otc-sheet-title" id="otc-yours-title">
        {props.me.rookie ? "Your rookies" : "That's your team"}
      </h2>
      {props.line === null ? null : <p class="otc-yours-line">{props.line}</p>}
      <Roster me={props.me} picker={props.picker} clubs />
    </section>
  );
}
