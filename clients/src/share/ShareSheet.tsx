/**
 * The sheet a Share button opens: the picture as it will be sent, then the phone's share
 * sheet, the clipboard or a saved file. The picture is drawn when the sheet opens, so it
 * is ready when a button is tapped (browsers only share straight from a tap).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { noteShared, type ShareHow } from "../core/reports";
import { CopyText } from "../league/CopyText";
import { browserTabHistory, type TabHistory } from "../league/tab-history";
import { showDialog, useOverPage, useSlide } from "../site/over-page";
import { fitScale, HEIGHT, loadFonts, WIDTH, type Card } from "./canvas";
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
  const [width, height] = card.size ?? [WIDTH, HEIGHT];
  const scale = fitScale(width, height);
  canvas.width = Math.floor(width * scale);
  canvas.height = Math.floor(height * scale);
  const context = canvas.getContext("2d");
  if (context === null) throw new Error("no canvas");
  if (scale < 1) context.scale(scale, scale);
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
function usePicture(card: Card | null): Picture | null | false {
  const [drawn, setDrawn] = useState<Picture | null | false>(null);
  useEffect(() => {
    if (card === null) return;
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
  const { file, card } = props.made;
  // Counted only once it has worked, and not when the phone's sheet was closed (#1182).
  const count = (how: ShareHow): void => {
    if (card.kind !== undefined) noteShared(card.kind, how);
  };
  const [said, setSaid] = useState("");
  const shares = canShareFile(file);
  const tried = (work: Promise<unknown>, how: ShareHow, done: string): void => {
    work.then(
      (outcome) => {
        setSaid(done);
        if (outcome !== "closed") count(how);
      },
      () => setSaid(FAILED),
    );
  };
  const copy = (): void => {
    const item = new ClipboardItem({ "image/png": Promise.resolve<Blob>(file) });
    tried(navigator.clipboard.write([item]), "copy", "Copied.");
  };
  return (
    <>
      <div class="ots-cardshare-buttons">
        {shares && (
          <button
            type="button"
            class="ot-btn ots-cardshare-lead"
            data-kind="primary"
            onClick={() => tried(shareFile(file), "share", "")}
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
            count("save");
          }}
        >
          Save picture
        </button>
      </div>
      <p role="status">{said}</p>
    </>
  );
}

/** Whether a tap landed beside the sheet: its own padding is the dialog too. */
function beside(box: HTMLElement | null, event: MouseEvent): boolean {
  if (box === null || event.target !== box) return false;
  const { top, bottom, left, right } = box.getBoundingClientRect();
  const { clientX: x, clientY: y } = event;
  return x < left || x > right || y < top || y > bottom;
}

/** Opens and closes like every sheet (site/over-page.ts): Back closes it, not the page. The
 * button that opened it takes the focus back itself (ShareButton.tsx). */
export function ShareSheet(props: {
  /** `null`: there is no picture to make yet, and `nothing` says why. */
  readonly card: Card | null;
  readonly nothing?: string;
  /** The same in words, for a chat: copied beside the picture's buttons. */
  readonly text?: string;
  readonly onClose: () => void;
  readonly children?: ComponentChildren;
}): JSX.Element {
  const history = useRef<TabHistory | null>(null);
  history.current ??= browserTabHistory(window);
  const { box, close } = useOverPage({
    tabHistory: history.current,
    from: null,
    show: showDialog,
    onClose: props.onClose,
  });
  const slide = useSlide(box, () => close());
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
      onClick={(e) => {
        if (beside(box.current, e)) close();
      }}
    >
      <style>{SHARE_STYLES}</style>
      <div class="ots-cardshare-head" {...slide}>
        <span class="ots-cardshare-grab" aria-hidden="true" />
        <h2 id="ots-cardshare-title">
          {props.text === undefined ? "Share this card" : "Share the season"}
        </h2>
        <button type="button" class="ot-btn" onClick={() => close()}>
          Close
        </button>
      </div>
      {props.card === null ? (
        <p role="status">{props.nothing}</p>
      ) : made ? (
        <img
          src={made.url}
          alt={made.card.alt}
          style={made.card.size && { aspectRatio: made.card.size.join(" / ") }}
        />
      ) : (
        <div class="ots-cardshare-wait" role="status">
          {made === false ? "This browser couldn't make the picture." : "Drawing your card…"}
        </div>
      )}
      {props.children}
      {props.card !== null && made && <Buttons key={made.card.alt} made={made} />}
      {props.text !== undefined && (
        <div class="ots-cardshare-buttons">
          <CopyText text={props.text} label="Copy as text" name="The awards in words" />
        </div>
      )}
      {(props.card !== null || props.text === undefined) && <p>{PRIVACY_LINE}</p>}
    </dialog>
  );
}
