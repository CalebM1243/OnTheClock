/** The My notes view, fetched when it is opened: the file reading and writing it holds would
 * otherwise come with every visit to the board. */
import type { ComponentProps, JSX } from "preact";

import { part } from "../site/later";
import type { NotesView } from "./NotesView";

const code = part(
  "notes",
  () => import("./NotesView"),
  // The rest of its styles are the board's.
  (module) => module.SINCE_CSS,
);

export function NotesLater(props: ComponentProps<typeof NotesView>): JSX.Element {
  const it = code.useIt("your notes");
  return it.here === null ? it.wait : <it.here.NotesView {...props} />;
}
