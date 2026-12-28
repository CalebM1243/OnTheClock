/**
 * A Share button for any sheet: the sheet's script is fetched at the first press. On its
 * own, so a page outside League doesn't load the League cards' rules with it.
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
      <button ref={button} type="button" class="ot-btn ots-cardshare-open" onClick={press}>
        <Icon name="share" />
        {props.label ?? "Share"}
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
