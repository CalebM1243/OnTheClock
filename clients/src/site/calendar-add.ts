/** What a tap on "Add to calendar" does. Loaded apart, to keep the pages' first load
 * small. */
import { canShareFile, downloadFile, shareFile } from "../share/hand-over";
import { calendarText, type DraftEvent } from "./calendar-file";

type About = Pick<DraftEvent, "name" | "league" | "startMs">;

/** An app on an iPhone's home screen may not download files: there the share sheet opens. */
const onIphoneHomeScreen = (): boolean =>
  (navigator as Navigator & { standalone?: boolean }).standalone === true;

function fileFor(about: About): File {
  const link = new URL("/app/", location.href).href;
  const text = calendarText({ ...about, nowMs: Date.now(), link });
  return new File([text], "draft.ics", { type: "text/calendar" });
}

/** Whether this browser can hand the file over at all. */
export function canAdd(about: About): boolean {
  return !onIphoneHomeScreen() || canShareFile(fileFor(about));
}

export function add(about: About): void {
  const file = fileFor(about);
  if (onIphoneHomeScreen()) void shareFile(file).catch(() => undefined);
  else downloadFile(file);
}
