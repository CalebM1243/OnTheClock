/** The website's words for the tags. The extension keeps its own (core/tags.ts) until its
 * next release. */
import { TAG_WORDS, type TagKind } from "./tags";

export const WEB_TAG_WORDS: Readonly<Record<TagKind, string>> = {
  ...TAG_WORDS,
  target: "On my list",
};
