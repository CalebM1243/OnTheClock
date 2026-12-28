/** "Share" on the steals and busts page: the sheet's script is fetched at the first press. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { ValuesData } from "../share/season-values-card";
import { Icon } from "../site/Icon";

type Sheet = typeof import("../share/SeasonValuesSheet").SeasonValuesSheet;

export function SavePicture(props: ValuesData): JSX.Element {
  const [open, setOpen] = useState<{ readonly Sheet: Sheet } | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone: Safari gives a tapped button no focus.
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    import("../share/SeasonValuesSheet").then(
      (m) => setOpen({ Sheet: m.SeasonValuesSheet }),
      () => setFailed(true),
    );
  };
  return (
    <>
      <button ref={button} type="button" class="ot-btn ots-cardshare-open" onClick={press}>
        <Icon name="share" />
        Share the top five
      </button>
      {failed && (
        <p class="otd-problem" role="alert">
          The picture didn't load. Try again.
        </p>
      )}
      {open !== null && <open.Sheet {...props} onClose={() => setOpen(null)} />}
    </>
  );
}
