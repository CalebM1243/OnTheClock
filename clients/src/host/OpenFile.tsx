/** "Open a file": a draft saved on this computer or another. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { parseDraft } from "./keep";
import type { Draft } from "./model";

export function OpenFile(props: { readonly onDraft: (draft: Draft) => void }): JSX.Element {
  const [wrong, setWrong] = useState(false);
  const open = async (input: HTMLInputElement): Promise<void> => {
    const file = input.files?.[0];
    input.value = "";
    if (file === undefined) return;
    const draft = parseDraft(await file.text().catch(() => null));
    setWrong(draft === null);
    if (draft !== null) props.onDraft(draft);
  };
  return (
    <>
      <label class="ot-btn oth-file">
        Open a file
        <input
          type="file"
          accept="application/json,.json"
          class="ot-sr"
          onChange={(event) => void open(event.currentTarget)}
        />
      </label>
      {wrong && <p role="alert">That file isn't a saved draft.</p>}
    </>
  );
}
