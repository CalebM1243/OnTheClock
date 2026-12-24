/**
 * The season recap: league awards as cards that screenshot well. Sharing is
 * copy-only (text or a screenshot you take): there is no public link.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { TeamDisc } from "../site/TeamDisc";
import { YOU } from "./names";
import { Figure } from "./TeamRow";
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
    <section class="otl-page otr-recap" aria-labelledby="otr-title">
      <div class="otl-headline">
        <h2 id="otr-title" data-page-heading>
          The season's awards
        </h2>
        <span class="otr-share">
          <span role="status">{said}</span>
          <button type="button" class="ot-btn" data-kind="primary" onClick={copy}>
            Copy as text
          </button>
        </span>
      </div>
      <ul class="otr-grid">
        {awards.map((a, i) => (
          <li key={a.id} class={`ots-card otr-award${i === 0 ? " otl-leadcard" : ""}`}>
            {a.team !== undefined && (
              <TeamDisc
                team={a.team}
                name={a.mine === undefined ? a.winner : `${a.mine}${YOU}`}
                size={i === 0 ? "l" : "m"}
              />
            )}
            <span class="otl-team-words">
              <span class="otl-kicker">{a.title}</span>
              <strong class="otr-winner">{a.winner}</strong>
              {a.detail !== "" && <span class="otl-team-sub">{a.detail}</span>}
            </span>
            {a.stat !== "" && (
              <Figure
                tone={a.stat.startsWith("+") ? "up" : a.stat.startsWith("-") ? "down" : "flat"}
              >
                {a.stat}
                {a.under !== undefined && <span class="otr-under">{a.under}</span>}
              </Figure>
            )}
          </li>
        ))}
      </ul>
      <p class="otl-note">
        Hindsight: every award looks back at weeks already played. Trade and pickup awards use the
        Trades and pickups tab's grades. Bench points and luck count the regular season only.
      </p>
    </section>
  );
}
