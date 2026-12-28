/**
 * "Paste your own rankings" on My notes: the button, the sheet it opens (its script comes at
 * the first use) and the line that undoes a paste (issue #2069). The host sits over the
 * Board's views, so the sheet stays when My notes is drawn anew.
 */
import { createContext, type ComponentChildren, type FunctionComponent, type JSX } from "preact";
import { useCallback, useContext, useState } from "preact/hooks";

import type { BoardOut } from "../core/api.gen";
import type { PasteRankingsProps } from "./PasteRankings";
import type { NoteActions } from "./views";

export const PasteContext = createContext<((from: HTMLElement) => void) | null>(null);

export function PasteHost(props: {
  readonly board: BoardOut;
  readonly notes: NoteActions;
  readonly children: ComponentChildren;
}): JSX.Element {
  const [Paste, setPaste] = useState<FunctionComponent<PasteRankingsProps> | null>(null);
  const [from, setFrom] = useState<HTMLElement | null>(null);
  const [failed, setFailed] = useState(false);
  const open = useCallback((button: HTMLElement): void => {
    setFailed(false);
    void import("./PasteRankings").then(
      (module) => {
        setPaste(() => module.PasteRankings);
        setFrom(button);
      },
      () => setFailed(true),
    );
  }, []);
  return (
    <PasteContext.Provider value={open}>
      {props.children}
      {failed && (
        <p class="otd-problem" role="alert">
          That didn't load. Check your internet, then try again.
        </p>
      )}
      {Paste !== null && from !== null && (
        <Paste board={props.board} notes={props.notes} from={from} onClose={() => setFrom(null)} />
      )}
    </PasteContext.Provider>
  );
}

export function PasteButton(): JSX.Element | null {
  const open = useContext(PasteContext);
  if (open === null) return null;
  return (
    <button type="button" class="otb-quiet" onClick={(event) => open(event.currentTarget)}>
      Paste your own rankings
    </button>
  );
}

export function PastedLine({ notes }: { readonly notes: NoteActions }): JSX.Element {
  const [said, setSaid] = useState("");
  const [busy, setBusy] = useState(false);
  const paste = notes.pasted;
  const undo = (): void => {
    setBusy(true);
    void paste?.undo().then((text) => {
      setBusy(false);
      setSaid(text);
    });
  };
  return (
    <>
      {paste && (
        <p class="otb-empty">
          {paste.count} player{paste.count === 1 ? "" : "s"} from your rankings saved.{" "}
          <button type="button" class="otb-link" disabled={busy} onClick={undo}>
            Undo
          </button>
        </p>
      )}
      <p class="otb-empty" role="status">
        {paste && said === "Undone." ? "" : said}
      </p>
    </>
  );
}
