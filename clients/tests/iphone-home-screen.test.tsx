/** What an iPhone's home screen app can't do by itself: keep a download, and print. */
import { cleanup, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { download } from "../src/host/exports";
import { downloadFile } from "../src/share/hand-over";
import { PRINT_NOTE, PrintNote } from "../src/site/PrintNote";

const file = new File(["a,b"], "draft.csv", { type: "text/csv" });

/** The browser as it is here: on the home screen or not, with a share sheet or not. */
function phone(standalone: boolean | undefined, takes: boolean) {
  const share = vi.fn(() => Promise.resolve());
  vi.stubGlobal("navigator", { standalone, share, canShare: () => takes });
  const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
  URL.createObjectURL = vi.fn(() => "blob:made");
  URL.revokeObjectURL = vi.fn();
  return { share, click };
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("a file on an iPhone's home screen", () => {
  it("goes to the share sheet, not to a download", () => {
    const { share, click } = phone(true, true);
    downloadFile(file);
    expect(share).toHaveBeenCalledWith({ files: [file] });
    expect(click).not.toHaveBeenCalled();
  });

  it("is downloaded when the share sheet refuses to open", async () => {
    const { share, click } = phone(true, true);
    share.mockRejectedValueOnce(new DOMException("too late", "NotAllowedError"));
    downloadFile(file);
    await vi.waitFor(() => expect(click).toHaveBeenCalledOnce());
  });

  it("is not downloaded when the person closes the sheet", async () => {
    const { share, click } = phone(true, true);
    share.mockRejectedValueOnce(new DOMException("closed", "AbortError"));
    downloadFile(file);
    await new Promise((done) => setTimeout(done));
    expect(click).not.toHaveBeenCalled();
  });

  it("is still downloaded where the share sheet takes no such file", () => {
    const { share, click } = phone(true, false);
    downloadFile(file);
    expect(share).not.toHaveBeenCalled();
    expect(click).toHaveBeenCalledOnce();
  });

  it("is downloaded in Safari and everywhere else", () => {
    for (const standalone of [false, undefined]) {
      const { share, click } = phone(standalone, true);
      downloadFile(file);
      expect(share).not.toHaveBeenCalled();
      expect(click).toHaveBeenCalled();
      vi.restoreAllMocks();
    }
  });

  it("covers the files of a draft you host", () => {
    const { share } = phone(true, true);
    download("draft-board.png", new Blob(["x"], { type: "image/png" }));
    expect(share).toHaveBeenCalledOnce();
  });
});

describe("the note under Print", () => {
  it("shows only on the home screen", () => {
    phone(true, true);
    render(<PrintNote />);
    expect(screen.getByText(PRINT_NOTE)).toBeTruthy();
    cleanup();
    phone(false, true);
    render(<PrintNote />);
    expect(screen.queryByText(PRINT_NOTE)).toBeNull();
  });
});
