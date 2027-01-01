/** What the page is, in fixed words, until the first board arrives. The build draws them into
 * the HTML (`draw.tsx`), so they read without scripts. */
import type { JSX } from "preact";

export function Intro(): JSX.Element {
  return (
    <section class="try-intro">
      <h2>Try a mock draft</h2>
      <p class="try-lead">Four picks, no account.</p>
      <ul>
        <li>You pick sixth in a 12-team draft.</li>
        <li>Each turn, take our pick or one of three others.</li>
        <li>The computer drafts the rest, and you see your grade.</li>
      </ul>
      <p>
        <a href="../guide/">How it works ›</a>
      </p>
    </section>
  );
}
