/** A button that copies a few words. Where the clipboard is blocked they are shown, selected. */
import type { JSX } from "preact";
import { useContext, useEffect, useRef, useState } from "preact/hooks";
import { Icon } from "../site/Icon";
import { OnlyPages } from "./limit";

export function CopyText(props: {
  readonly text: string;
  readonly label: string;
  /** What the box of words is, where they have to be copied by hand. */
  readonly name: string;
}): JSX.Element | null {
  const sample = useContext(OnlyPages) !== null;
  const { text } = props;
  const [kept, setKept] = useState<{ text: string; how: "copied" | "shown" } | null>(null);
  // A page that changes its words (another view, newer scores) has not copied the new ones.
  const done = kept?.text === text ? kept.how : null;
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (done === "shown") box.current?.select();
  }, [done]);
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setKept({ text, how: "shown" });
      return;
    }
    clipboard.writeText(text).then(
      () => setKept({ text, how: "copied" }),
      () => setKept({ text, how: "shown" }),
    );
  };
  // A made-up league is not passed on.
  if (sample) return null;
  return (
    <>
      {/* Its own new words are read out: focus stays on it. */}
      <button type="button" class="ot-btn" aria-live="polite" onClick={copy}>
        {done === "copied" ? (
          <>
            <Icon name="check" size={18} /> Copied
          </>
        ) : (
          props.label
        )}
      </button>
      {done === "shown" && (
        <textarea ref={box} readOnly rows={3} aria-label={props.name} value={text} />
      )}
    </>
  );
}
