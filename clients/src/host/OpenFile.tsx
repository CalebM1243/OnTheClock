/** "Open a file": a draft saved on this computer or another. */
import type { JSX } from "preact";
import { useRef, useState } from "preact/hooks";

import { type Held, parseHeld } from "./keep";

export function OpenFile(props: { readonly onDraft: (draft: Held) => void }): JSX.Element {
  const [wrong, setWrong] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  const open = async (chosen: HTMLInputElement): Promise<void> => {
    const file = chosen.files?.[0];
    chosen.value = "";
    if (file === undefined) return;
    const draft = parseHeld(await file.text().catch(() => null));
    setWrong(draft === null);
    if (draft !== null) props.onDraft(draft);
  };
  return (
    <>
      <button type="button" class="ot-btn" onClick={() => input.current?.click()}>
        Open a file
      </button>
      <input
        ref={input}
        type="file"
        accept="application/json,.json"
        hidden
        onChange={(event) => void open(event.currentTarget)}
      />
      {wrong && <p role="alert">That file isn't a saved draft.</p>}
    </>
  );
}
