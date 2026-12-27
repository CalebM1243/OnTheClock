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
  const [done, setDone] = useState<"copied" | "shown" | null>(null);
  const box = useRef<HTMLTextAreaElement>(null);
  useEffect(() => {
    if (done === "shown") box.current?.select();
  }, [done]);
  const copy = (): void => {
    const clipboard = typeof navigator === "undefined" ? undefined : navigator.clipboard;
    if (clipboard === undefined) {
      setDone("shown");
      return;
    }
    clipboard.writeText(text).then(
      () => setDone("copied"),
      () => setDone("shown"),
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
