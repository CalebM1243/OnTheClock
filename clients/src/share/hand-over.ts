/** Giving a file made in the page to the person: the phone's share sheet, or a download. */
type FileNavigator = Navigator & {
  canShare?: (data: { files: File[] }) => boolean;
  share?: (data: { files: File[]; title?: string }) => Promise<void>;
};

/** Whether this browser has a share sheet that takes `file`. */
export function canShareFile(file: File): boolean {
  const nav = navigator as FileNavigator;
  return nav.share !== undefined && (nav.canShare?.({ files: [file] }) ?? false);
}

/** Open the share sheet. Call it straight from a tap: browsers allow it only then. A
 * closed sheet is `"closed"`, not an error. */
export async function shareFile(file: File, title?: string): Promise<"shared" | "closed"> {
  const nav = navigator as FileNavigator;
  try {
    await nav.share?.(title === undefined ? { files: [file] } : { files: [file], title });
    return "shared";
  } catch (error) {
    if ((error as { name?: string }).name === "AbortError") return "closed";
    throw error;
  }
}

/** Opened from an iPhone's or iPad's home screen (only they say `standalone`). */
export const onIphoneHomeScreen = (): boolean =>
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

export function downloadFile(file: File): void {
  // There a download opens a preview with no way back to the app: the share sheet saves it.
  // A sheet that won't open (the tap too long ago) still leaves the download.
  if (onIphoneHomeScreen() && canShareFile(file))
    void shareFile(file).catch(() => linkDownload(file));
  else linkDownload(file);
}

function linkDownload(file: File): void {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.name;
  document.body.append(link);
  link.click();
  link.remove();
  setTimeout(() => URL.revokeObjectURL(url), 10_000);
}
