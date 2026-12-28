/** A button that copies a few words. Where the clipboard is blocked they are shown, selected. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

export function CopyText(props: {
  readonly text: string;
  readonly label: string;
  /** What the box of words is, where they have to be copied by hand. */
  readonly name: string;
}): JSX.Element {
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
  return (
    <>
      <button type="button" class="ot-btn" onClick={copy}>
        {done === "copied" ? "Copied" : props.label}
      </button>
      {done === "shown" && (
        <textarea ref={box} readOnly rows={3} aria-label={props.name} value={text} />
      )}
    </>
  );
}
