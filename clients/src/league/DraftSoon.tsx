/** Over This week in a league whose teams keep players, while its draft is still to come:
 * when it is, and on its day the way to follow it (issue #1406). */
import type { JSX } from "preact";

import { draftWords } from "./draft-date";
import type { ComingDraft } from "./draft-state";

export function DraftSoon(props: {
  readonly draft: ComingDraft;
  readonly now: number;
}): JSX.Element {
  const { draft } = props;
  const words = draftWords(draft, props.now);
  return (
    <section class="ots-card otl-leadcard" aria-label="Your draft">
      <p>
        {words.title !== null && <strong>{words.title}. </strong>}
        {words.line}
      </p>
      {words.today && draft.id !== null && (
        <a
          class="ot-btn"
          data-kind="primary"
          href={`/app/?${new URLSearchParams({ draft: draft.id })}`}
        >
          Follow the draft
        </a>
      )}
    </section>
  );
}
