/** "Save as a spreadsheet", beside Print (#2070): the share menu where it takes files, else a
 * download. Made in the page, so it works on a sheet opened with no signal. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { canShareFile, downloadFile, shareFile } from "../share/hand-over";
import { sheetFileName } from "./sheet-file";

/** Call it straight from the tap: browsers open the share menu only then. */
async function handOver(file: File): Promise<void> {
  if (canShareFile(file)) {
    try {
      await shareFile(file, file.name);
      return;
    } catch {
      // Anything but a closed menu: a plain download still works.
    }
  }
  downloadFile(file);
}

export function SaveSheet(props: { readonly text: () => string }): JSX.Element {
  const [failed, setFailed] = useState(false);
  const save = async (): Promise<void> => {
    setFailed(false);
    try {
      const file = new File([props.text()], sheetFileName(new Date()), { type: "text/csv" });
      await handOver(file);
    } catch {
      setFailed(true);
    }
  };
  return (
    <>
      <button type="button" class="cs-noprint cs-back" onClick={() => void save()}>
        Save as a spreadsheet
      </button>
      {failed && (
        <p class="cs-noprint" role="status">
          This browser couldn't save it. Print it instead.
        </p>
      )}
    </>
  );
}
