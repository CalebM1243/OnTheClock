/** A long explanation folded under one line, so it doesn't push the advice down. */
import type { ComponentChildren, JSX } from "preact";

export function More(props: {
  readonly label: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  return (
    <details class="otl-more">
      <summary>{props.label}</summary>
      {props.children}
    </details>
  );
}
