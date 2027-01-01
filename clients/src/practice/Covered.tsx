/** What stands in the panel's place while the person drafts with the advice hidden. */
import type { JSX } from "preact";

export function Covered(props: { readonly onShow: () => void }): JSX.Element {
  return (
    <section class="otp-covered" aria-label="Advice">
      <h2>Advice is hidden</h2>
      <p>
        Pick your own players from the list. At the end you see how often you and the advice agreed.
      </p>
      <button type="button" class="otp-secondary" onClick={props.onShow}>
        Show the advice
      </button>
    </section>
  );
}
