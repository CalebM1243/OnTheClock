/** "Read the preview" on the matchup card (issue #2201). Only this is in the page: the
 * preview is one extra script, fetched at the first tap. */
import type { FunctionComponent, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { Icon } from "../site/Icon";
import { onPreviewWish, takePreviewWish } from "./preview-wish";
import type { PreviewProps } from "./Preview";

export type PreviewLinkProps = Omit<PreviewProps, "from" | "onClose"> & {
  /** Every starter's game is over: the card says the result and there is no link. */
  readonly over?: boolean;
};

export function PreviewLink(props: PreviewLinkProps): JSX.Element {
  const [Sheet, setSheet] = useState<FunctionComponent<PreviewProps> | null>(null);
  const [open, setOpen] = useState(false);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const over = useRef(false);
  over.current = props.over === true;
  const started = props.page?.started === true;
  const show = (): void => {
    setFailed(false);
    import("./Preview").then(
      (module) => {
        setSheet(() => module.PreviewSheet);
        setOpen(true);
      },
      () => setFailed(true),
    );
  };
  useEffect(() => {
    const asked = (): void => {
      // Taken either way: with the games over, the address only opens This week.
      if (takePreviewWish() && !over.current) show();
    };
    asked();
    return onPreviewWish(asked);
  }, []);
  return (
    <>
      {props.over !== true && (
        <button
          ref={button}
          type="button"
          class="otl-preview-link"
          data-left={started || undefined}
          onClick={show}
        >
          {started ? "Who is still to play" : "Read the preview"}
          <Icon name="chevron-right" />
        </button>
      )}
      {failed && (
        <p class="otl-note" role="alert">
          The preview didn't load. Try again.
        </p>
      )}
      {open && Sheet !== null && (
        <Sheet {...props} from={button.current} onClose={() => setOpen(false)} />
      )}
    </>
  );
}
