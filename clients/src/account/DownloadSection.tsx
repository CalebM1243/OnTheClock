import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { canShareFile, downloadFile, shareFile } from "../share/hand-over";
import { DATA_FILE, type loadData } from "./load";

export type DownloadCall = () => ReturnType<typeof loadData>;

/** A copy of everything kept, saved as one file. */
export function DownloadSection(props: { readonly onDownload: DownloadCall }): JSX.Element {
  const [busy, setBusy] = useState(false);
  const [said, setSaid] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  // Where the browser has a share sheet (an iPhone's "Save to Files"), it opens only
  // straight from a tap, so the file waits for one.
  const [file, setFile] = useState<File | null>(null);
  const get = (): void => {
    setBusy(true);
    setProblem(null);
    setSaid(null);
    void props.onDownload().then((result) => {
      setBusy(false);
      if (result.kind !== "ok") {
        setProblem(
          result.kind === "problem"
            ? result.message
            : "You're no longer signed in. Reload the page and sign in again.",
        );
        return;
      }
      const made = new File([result.text], DATA_FILE, { type: "application/json" });
      if (canShareFile(made)) {
        setFile(made);
        setSaid("Your file is ready.");
      } else {
        downloadFile(made);
        setSaid(`Saved as ${DATA_FILE}.`);
      }
    });
  };
  const save = (ready: File): void => {
    void shareFile(ready).catch(() => downloadFile(ready));
  };
  return (
    <section class="ots-card" aria-labelledby="ota-download">
      <h2 id="ota-download">Download your data</h2>
      <p>One file with everything listed above, to keep or read. It holds no passwords or keys.</p>
      {/* One button that changes its job, so the keyboard stays where it was. */}
      <button
        type="button"
        class="ot-btn"
        aria-disabled={busy}
        onClick={() => {
          if (file !== null) save(file);
          else if (!busy) get();
        }}
      >
        {busy ? "Getting your data…" : file !== null ? "Save the file" : "Download my data"}
      </button>
      <p aria-live="polite">{said}</p>
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}
