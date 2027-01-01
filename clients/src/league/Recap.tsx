/**
 * The season recap: league awards as cards that screenshot well. Sharing is
 * copy-only (text or a screenshot you take): there is no public link. This is the page
 * while the season is played; RecapEnd.tsx is the page once it is over.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { ShareSeason } from "../share/ShareSeason";
import { AwardCard, AwardGrid, HindsightNote, marked, YourAwards } from "./AwardCards";
import { buildAwards, recapText, type RecapInput } from "./recap-text";
import { seasonResult } from "./season-result";

export function Recap(props: {
  readonly input: RecapInput;
  /** The person's own team: marked in the cards, never in the text to paste. */
  readonly you?: number | null | undefined;
  /** A season still being played isn't "the season's awards". */
  readonly heading?: string | undefined;
}): JSX.Element {
  const { input, you, heading = "The season's awards" } = props;
  const awards = buildAwards(input);
  const [said, setSaid] = useState("");
  if (awards.length === 0) {
    return <p class="ots-status">No awards yet: they appear once weeks have been played.</p>;
  }
  const all = marked(awards, input, you);
  const mine = all.filter((a) => a.mine !== undefined);
  const [lead] = all;
  const rest = mine.length > 0 ? all.filter((a) => a.mine === undefined) : all.slice(1);
  const season = you === null || you === undefined ? null : seasonResult(input, you);
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setSaid("Copying isn't available here.");
      return;
    }
    clipboard.writeText(recapText(awards)).then(
      () => setSaid("Copied the recap."),
      () => setSaid("Your browser didn't allow copying."),
    );
  };
  return (
    <section class="otl-page otr-recap" aria-labelledby="otr-title">
      <div class="otl-headline">
        <h2 id="otr-title" data-page-heading>
          {heading}
        </h2>
        <span class="otr-share">
          <span role="status">{said}</span>
          <button type="button" class="ot-btn" data-kind="primary" onClick={copy}>
            Copy as text
          </button>
          {season !== null && <ShareSeason result={season} />}
          <a class="ot-btn" href="../record/">
            Lineup record
          </a>
        </span>
      </div>
      {mine.length > 0 ? <YourAwards awards={mine} /> : lead && <AwardCard award={lead} lead />}
      <AwardGrid awards={rest} />
      <p>
        <a class="ot-btn" href="#all-league">
          The all-league team
        </a>
      </p>
      <HindsightNote />
    </section>
  );
}
