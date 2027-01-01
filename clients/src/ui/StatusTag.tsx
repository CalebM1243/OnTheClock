import type { JSX } from "preact";

import { statusWords } from "../core/injury-status";

const saysToIr = (tag: string | undefined, beside: unknown): boolean =>
  tag === "IR" && typeof beside === "string" && /\bto IR\b/.test(beside);

/** "Q" under a face; the other tags are short enough as they are. */
function tagText(status: string, short?: boolean, season?: string | null): string {
  const known = statusWords(status);
  const tag = short && known?.tag === "Questionable" ? "Q" : (known?.tag ?? status);
  return season ? `${tag}, ${season}` : tag;
}

/** The tag of `InjuryTag` where it can't open: in a row that is a button itself, or a list of
 * many. A status we have no words for keeps its own, so none is ever hidden. */
export function StatusTag(props: {
  readonly status: string;
  /** What it means here, for hover and a screen reader; else the status in words. */
  readonly about?: string | undefined;
  /** The season it is from, when that is not the one shown. */
  readonly season?: string | null | undefined;
  /** The few-letter tag, where a long one doesn't fit; the words are still read out. */
  readonly short?: boolean | undefined;
  /** The words beside it. Where they already say "to IR", an IR tag is only read out. */
  readonly beside?: unknown;
}): JSX.Element {
  const { status, about, season, short, beside } = props;
  const known = statusWords(status);
  const tag = tagText(status, short, season);
  const words = about ?? known?.words ?? status;
  if (saysToIr(known?.tag, beside)) {
    return <span class="ot-sr">{words}</span>;
  }
  return (
    <span class="op-injury" data-quiet={known?.quiet === true ? "true" : "false"} title={about}>
      {words === tag.toLowerCase() || words === tag ? (
        tag
      ) : (
        <>
          <span aria-hidden="true">{tag}</span>
          <span class="ot-sr">{words}</span>
        </>
      )}
    </span>
  );
}
