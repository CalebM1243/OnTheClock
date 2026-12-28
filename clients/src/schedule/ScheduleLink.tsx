/** The way to the schedule from a prep page. */
import type { JSX } from "preact";

export function ScheduleLink(props: { readonly class?: string }): JSX.Element {
  return (
    <p class={`ot-next ${props.class ?? ""}`.trim()}>
      <a class="ot-next-how" href="/app/schedule/">
        NFL schedule and byes
      </a>
    </p>
  );
}
