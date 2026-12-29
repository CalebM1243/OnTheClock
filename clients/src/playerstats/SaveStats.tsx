/** "Save as spreadsheet": the share menu where it takes files, else a download. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { canShareFile, downloadFile, shareFile } from "../share/hand-over";

export function SaveStats(props: {
  readonly name: string;
  readonly text: () => string;
}): JSX.Element {
  const [failed, setFailed] = useState(false);
  const save = async (): Promise<void> => {
    setFailed(false);
    try {
      const file = new File([props.text()], props.name, { type: "text/csv" });
      // Straight from the tap: browsers open the share menu only then.
      if (canShareFile(file)) {
        try {
          await shareFile(file, file.name);
          return;
        } catch {
          // Anything but a closed menu: a plain download still works.
        }
      }
      downloadFile(file);
    } catch {
      setFailed(true);
    }
  };
  return (
    <>
      <button type="button" class="ot-btn otps-save" onClick={() => void save()}>
        Save as spreadsheet
      </button>
      {failed && <p role="status">This browser couldn't save it.</p>}
    </>
  );
}
