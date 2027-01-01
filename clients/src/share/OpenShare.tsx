/**
 * A button that opens a share sheet. Only this is in a page: the sheet, the cards and the
 * drawing are one extra script, fetched at the first press.
 */
import type { FunctionComponent, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { Icon } from "../site/Icon";

interface Sheet {
  readonly onClose: () => void;
}

export function ShareButton<P>(props: {
  readonly load: () => Promise<FunctionComponent<P & Sheet>>;
  readonly sheet: P;
  readonly label?: string;
  /** Only the share picture's mark, where a row has no room for the word. */
  readonly iconOnly?: boolean;
}): JSX.Element {
  const [open, setOpen] = useState<FunctionComponent<P & Sheet> | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone. Safari gives a tapped button no focus, so the
  // sheet can't find it by asking what had the focus.
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    props.load().then(
      (component) => setOpen(() => component),
      () => setFailed(true),
    );
  };
  const Open = open;
  return (
    <>
      <button
        ref={button}
        type="button"
        class="ot-btn ots-cardshare-open"
        aria-label={props.iconOnly ? (props.label ?? "Share") : undefined}
        onClick={press}
      >
        <Icon name="share" />
        {!props.iconOnly && (props.label ?? "Share")}
      </button>
      {failed && (
        <p class="otd-problem" role="alert">
          The share card didn't load. Try again.
        </p>
      )}
      {Open !== null && <Open {...props.sheet} onClose={() => setOpen(null)} />}
    </>
  );
}
