/** One quiet line about the league on a page that still has something to show. */
import type { JSX } from "preact";

import { GetExtension } from "../ui/GetExtension";
import { ESPN_404 } from "./load";

export function Note({ words }: { readonly words: string }): JSX.Element {
  return (
    <p role="status">
      {words}
      {words === ESPN_404 && <GetExtension linkOnly />}
    </p>
  );
}
