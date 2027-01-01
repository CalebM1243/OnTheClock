/** How far down the list the order is settled. The questions ask from the top. */
import type { JSX } from "preact";

export function Bar(props: { readonly reached: number; readonly total: number }): JSX.Element {
  const { reached, total } = props;
  const words = reached === 0 ? "Starting at the top" : `Down to ${reached + 1} of ${total}`;
  return (
    <div class="ott-progress">
      <div
        class="ott-bar"
        role="progressbar"
        aria-label="How far down the list"
        aria-valuemin={0}
        aria-valuemax={total - 1}
        aria-valuenow={reached}
        aria-valuetext={words}
      >
        <span style={{ width: `${total > 1 ? (100 * reached) / (total - 1) : 0}%` }} />
      </div>
      <p class="ott-count">{words}</p>
    </div>
  );
}
