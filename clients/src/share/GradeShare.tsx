/**
 * The draft grade's share box, in the report tab itself: in the extension's panel there is
 * no room for a dialog of its own, and the page's rules may block a picture address, so the
 * preview is the canvas.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import { noteShared, type ShareCard, type ShareHow } from "../core/reports";
import { gradeCardData, type GradeCardData, type OwnGrade } from "../core/grade-card";
import { HEIGHT, loadFonts, WIDTH } from "./canvas";
import { gradeCard } from "./grade-card";
import { canShareFile, downloadFile, shareFile } from "./hand-over";

/** Here and not with the panel's styles, so a page pays for them only when it shares. */
const STYLES = `
.otc-card-share { display: flex; flex-direction: column; gap: 8px; margin-top: 10px; }
.otc-card-share canvas { display: block; width: 100%; max-width: 320px; height: auto; margin: 0 auto; border-radius: var(--ot-radius-md, 10px); }
.otc-card-buttons { display: flex; flex-wrap: wrap; gap: 8px; }
.otc-card-buttons .otc-btn { flex: 1 1 130px; min-height: 44px; }
.otc-card-share .otc-card-note, .otc-card-share .otc-card-said { margin: 0; color: var(--muted); text-align: center; }
`;

const FAILED = "That didn't work. Use Save picture instead.";

const canCopy = (): boolean =>
  typeof ClipboardItem === "function" && navigator.clipboard?.write !== undefined;

/** Draws the card onto `box` and keeps it as a file, ready before any button is tapped
 * (browsers share and copy only straight from a tap). `false`: it could not be made. */
function useDrawn(data: GradeCardData) {
  const box = useRef<HTMLCanvasElement>(null);
  const [file, setFile] = useState<File | null | false>(null);
  useEffect(() => {
    let live = true;
    const card = gradeCard(data);
    const draw = async (): Promise<File> => {
      await loadFonts();
      const canvas = box.current;
      const context = canvas?.getContext("2d");
      if (!canvas || !context) throw new Error("no canvas");
      card.draw(context);
      const blob = await new Promise<Blob | null>((done) => canvas.toBlob(done, "image/png"));
      if (blob === null) throw new Error("no picture");
      return new File([blob], card.fileName, { type: "image/png" });
    };
    draw().then(
      (made) => live && setFile(made),
      () => live && setFile(false),
    );
    return () => {
      live = false;
    };
  }, [JSON.stringify(data)]);
  return { box, file };
}

function Buttons({ file, kind }: { readonly file: File; readonly kind: ShareCard }): JSX.Element {
  const [said, setSaid] = useState("");
  // Counted only once it has worked, and not when the phone's sheet was closed (#1182).
  const tried = (work: Promise<unknown>, how: ShareHow, done: string): void => {
    work.then(
      (outcome) => {
        setSaid(done);
        if (outcome !== "closed") noteShared(kind, how);
      },
      () => setSaid(FAILED),
    );
  };
  const copy = (): void => {
    const item = new ClipboardItem({ "image/png": Promise.resolve<Blob>(file) });
    tried(navigator.clipboard.write([item]), "copy", "Copied.");
  };
  // One button stands out, as on the other cards: Share where there is one, else Copy,
  // else Save.
  const ways = [
    canShareFile(file) && { words: "Share", go: () => tried(shareFile(file), "share", "") },
    canCopy() && { words: "Copy picture", go: copy },
    {
      words: "Save picture",
      go: () => {
        downloadFile(file);
        noteShared(kind, "save");
        setSaid("Saved.");
      },
    },
  ].filter((way) => way !== false);
  return (
    <>
      <div class="otc-card-buttons">
        {ways.map((way, i) => (
          <button
            key={way.words}
            type="button"
            class="otc-btn"
            data-primary={i === 0 ? "true" : undefined}
            onClick={way.go}
          >
            {way.words}
          </button>
        ))}
      </div>
      <p class="otc-card-said" role="status">
        {said}
      </p>
    </>
  );
}

export function GradeShare(props: {
  readonly own: OwnGrade;
  readonly onClose: () => void;
}): JSX.Element {
  const data = gradeCardData(props.own);
  const { box, file } = useDrawn(data);
  const card = useRef<HTMLElement>(null);
  // The button that was pressed is gone: a keyboard or screen reader starts at the card.
  useEffect(() => card.current?.focus({ preventScroll: true }), []);
  return (
    <section ref={card} tabIndex={-1} class="otc-card-share" aria-label="Share my grade">
      <style>{STYLES}</style>
      <canvas ref={box} width={WIDTH} height={HEIGHT} role="img" aria-label={gradeCard(data).alt} />
      {file === false && <p role="status">This browser couldn't make the picture.</p>}
      {file !== null && file !== false && (
        <Buttons
          file={file}
          kind={data.heading === "Draft grade" ? "draft-grade" : "practice-grade"}
        />
      )}
      <p class="otc-card-note">
        The picture is made on your device. It goes nowhere until you share it.
      </p>
      <button type="button" class="otc-btn" onClick={props.onClose}>
        Close
      </button>
    </section>
  );
}
