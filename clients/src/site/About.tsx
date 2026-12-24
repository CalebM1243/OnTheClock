/** Everything that explains a card or page, in one closed fold at its end: ages, sources,
 * caveats and how sure we are. What a person has to act on stays outside it. */
import type { ComponentChildren, JSX } from "preact";

export function About(props: {
  /** The closed line (default "About these numbers"). */
  readonly label?: string;
  /** How old the numbers are, as `ageText` words it ("7 min old"), "" when not known. */
  readonly age?: string;
  readonly children: ComponentChildren;
}): JSX.Element {
  const age = props.age ?? "";
  return (
    <details class="ots-about">
      <summary>
        <span>
          {props.label ?? "About these numbers"}
          {age !== "" && ` · updated ${age.replace(" old", " ago")}`}
        </span>
      </summary>
      {props.children}
    </details>
  );
}
