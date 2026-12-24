/**
 * The season recap: league awards as big colored cards that screenshot well. Sharing is
 * copy-only (text or a screenshot you take): there is no public link.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { buildAwards, recapText, type RecapInput } from "./recap";

export function Recap({ input }: { readonly input: RecapInput }): JSX.Element {
  const awards = buildAwards(input);
  const [said, setSaid] = useState("");
  if (awards.length === 0) {
    return <p class="ots-status">No awards yet: they appear once weeks have been played.</p>;
  }
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setSaid("Copying isn't available here.");
      return;
    }
    clipboard.writeText(recapText(awards)).then(
      () => setSaid("Copied the recap."),
      () => setSaid("Couldn't copy: the browser said no."),
    );
  };
  return (
    <section class="otr-recap" aria-labelledby="otr-title">
      <h2 id="otr-title" data-page-heading>
        Season recap
      </h2>
      <ul class="otr-grid">
        {awards.map((a) => (
          <li key={a.id} class={`otr-award otr-${a.tone}`}>
            <span class="otr-title">{a.title}</span>
            <strong class="otr-winner">{a.winner}</strong>
            <span class="otr-stat">{a.stat}</span>
            {a.detail !== "" && <span class="otr-detail">{a.detail}</span>}
          </li>
        ))}
      </ul>
      <p class="otl-note">
        Hindsight: every award looks back at weeks already played. Trade and pickup awards use the
        Trades and pickups tab's grades.
      </p>
      <div class="otr-share">
        <button type="button" class="otl-refresh" onClick={copy}>
          Copy as text
        </button>
        <span role="status">{said}</span>
      </div>
    </section>
  );
}
