/** Said over the tiers in a dynasty league (issue #1567): they rate one season, and its players
 * are kept for many. The way to the values that look further ahead is beside it. */
import type { JSX } from "preact";

export function ThisSeasonOnly(props: {
  /** The season whose numbers the tiers are made of; `null` when the answer doesn't say. */
  readonly season: string | number | null;
  readonly class: string;
  /** Left off paper, where a link leads nowhere. */
  readonly linkClass?: string;
}): JSX.Element {
  return (
    <p class={props.class}>
      {props.season === null
        ? "These tiers are for one season only."
        : `These tiers are for the ${props.season} season only.`}{" "}
      <a href="/app/dynasty/" class={props.linkClass}>
        Dynasty values
      </a>
    </p>
  );
}
