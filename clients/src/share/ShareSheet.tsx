/**
 * The sheet a Share button opens: the picture as it will be sent, then the phone's share
 * sheet, the clipboard or a saved file. The picture is drawn when the sheet opens, so it
 * is ready when a button is tapped (browsers only share straight from a tap).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import { browserTabHistory } from "../league/tab-history";
import { HEIGHT, loadFonts, WIDTH, type Card } from "./canvas";
import { canShareFile, downloadFile, shareFile } from "./hand-over";
import { SHARE_STYLES } from "./styles";

export const PRIVACY_LINE =
  "The picture is made on your device. It goes nowhere until you share it.";
const FAILED = "That didn't work. Use Save picture instead.";

interface Picture {
  readonly card: Card;
  readonly file: File;
  readonly url: string;
}

async function picture(card: Card): Promise<Picture> {
  await loadFonts();
  const canvas = document.createElement("canvas");
  canvas.width = WIDTH;
  canvas.height = HEIGHT;
  const context = canvas.getContext("2d");
  if (context === null) throw new Error("no canvas");
  card.draw(context);
  const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
  if (blob === null) throw new Error("no picture");
  const file = new File([blob], card.fileName, { type: "image/png" });
  // A data: address, because the page's security rules allow no other kind for pictures.
  return { card, file, url: canvas.toDataURL("image/png") };
}

const canCopy = (): boolean =>
  typeof ClipboardItem === "function" && navigator.clipboard?.write !== undefined;

/** The picture of `card`, `null` while it is drawn and `false` if it could not be. */
function usePicture(card: Card): Picture | null | false {
  const [drawn, setDrawn] = useState<Picture | null | false>(null);
  useEffect(() => {
    let live = true;
    picture(card).then(
      (made) => {
        if (live) setDrawn(made);
      },
      () => {
        if (live) setDrawn(false);
      },
    );
    return () => {
      live = false;
    };
  }, [card]);
  // Never offer the last picture while the next one is drawn: it may hold a name the
  // person has just left out.
  if (drawn === false) return false;
  return drawn?.card === card ? drawn : null;
}

function Buttons(props: { readonly made: Picture }): JSX.Element {
  const { file } = props.made;
  const [said, setSaid] = useState("");
  const shares = canShareFile(file);
  const tried = (work: Promise<unknown>, done: string): void => {
    work.then(
      () => setSaid(done),
      () => setSaid(FAILED),
    );
  };
  const copy = (): void => {
    const item = new ClipboardItem({ "image/png": Promise.resolve<Blob>(file) });
    tried(navigator.clipboard.write([item]), "Copied.");
  };
  return (
    <>
      <div class="ots-cardshare-buttons">
        {shares && (
          <button
            type="button"
            class="ot-btn ots-cardshare-lead"
            data-kind="primary"
            onClick={() => tried(shareFile(file), "")}
          >
            Share
          </button>
        )}
        {canCopy() && (
          <button
            type="button"
            class={shares ? "ot-btn" : "ot-btn ots-cardshare-lead"}
            data-kind={shares ? undefined : "primary"}
            onClick={copy}
          >
            Copy picture
          </button>
        )}
        <button
          type="button"
          class="ot-btn"
          onClick={() => {
            downloadFile(file);
            setSaid("Saved.");
          }}
        >
          Save picture
        </button>
      </div>
      <p role="status">{said}</p>
    </>
  );
}

/** A real dialog: focus moves in, Escape closes it, and so does the phone's Back button,
 * which would otherwise leave the page under it. The button that opened it takes the focus
 * back (ShareButton.tsx). */
function useDialog(onClose: () => void) {
  const box = useRef<HTMLDialogElement>(null);
  const back = useRef<(() => void) | undefined>(undefined);
  const latest = useRef(onClose);
  latest.current = onClose;
  // Before the first paint, so there is no moment in which Back would leave the page.
  useLayoutEffect(() => {
    const dialog = box.current;
    if (dialog?.showModal) dialog.showModal();
    else dialog?.setAttribute("open", "");
    const over = browserTabHistory(window).over?.(() => latest.current());
    back.current = over?.back;
    return over?.stop;
  }, []);
  const close = (): void => {
    const leave = back.current;
    back.current = undefined; // a second press has nothing left to close
    leave?.();
  };
  return { box, close };
}

export function ShareSheet(props: {
  readonly card: Card;
  readonly onClose: () => void;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const { box, close } = useDialog(props.onClose);
  const made = usePicture(props.card);
  return (
    <dialog
      ref={box}
      class="ots-cardshare"
      aria-labelledby="ots-cardshare-title"
      onCancel={(e) => {
        e.preventDefault();
        close();
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape") close();
      }}
    >
      <style>{SHARE_STYLES}</style>
      <div class="ots-cardshare-head">
        <h2 id="ots-cardshare-title">Share this card</h2>
        <button type="button" class="ot-btn" onClick={close}>
          Close
        </button>
      </div>
      {made ? (
        <img src={made.url} alt={made.card.alt} />
      ) : (
        <div class="ots-cardshare-wait" role="status">
          {made === false ? "This browser couldn't make the picture." : "Drawing your card…"}
        </div>
      )}
      {props.children}
      {made && <Buttons key={made.card.alt} made={made} />}
      <p>{PRIVACY_LINE}</p>
    </dialog>
  );
}
