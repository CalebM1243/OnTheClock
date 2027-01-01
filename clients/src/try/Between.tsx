/** The other teams' picks, one after another, about two seconds in all. Any press skips. */
import type { JSX, Ref } from "preact";
import { useLayoutEffect, useState } from "preact/hooks";

import { PlayerCell } from "../ui/PlayerPic";
import type { Seen } from "./data";
import { player } from "./TurnView";

export const BETWEEN_MS = 2000;

export function Between(props: {
  readonly picks: readonly Seen[];
  readonly onDone: () => void;
  /** Takes the keyboard while the others pick: the button that was pressed is gone. */
  readonly heading: Ref<HTMLHeadingElement>;
}): JSX.Element {
  const { picks, onDone } = props;
  const [shown, setShown] = useState(1);
  useLayoutEffect(() => {
    const step = setInterval(() => setShown((n) => n + 1), BETWEEN_MS / (picks.length + 1));
    const done = setTimeout(onDone, BETWEEN_MS);
    addEventListener("click", onDone);
    addEventListener("keydown", onDone);
    return () => {
      clearInterval(step);
      clearTimeout(done);
      removeEventListener("click", onDone);
      removeEventListener("keydown", onDone);
    };
  }, []);
  return (
    <section class="ots-card">
      <h2 ref={props.heading} tabIndex={-1}>
        The other teams are picking
      </h2>
      <ol class="try-list">
        {picks.slice(0, shown).map((p) => (
          <li key={p.pickNo}>
            <PlayerCell player={player(p)} source="sleeper" size="s" />
          </li>
        ))}
      </ol>
      <p class="try-line">Press anywhere to skip.</p>
    </section>
  );
}
