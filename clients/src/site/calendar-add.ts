/** What a tap on "Add to calendar" does. Loaded apart, to keep the pages' first load
 * small. */
import { canShareFile, downloadFile, onIphoneHomeScreen, shareFile } from "../share/hand-over";
import { calendarFile, calendarText, type CalendarEntry, type DraftEvent } from "./calendar-file";

type About = Pick<DraftEvent, "name" | "league" | "startMs">;

const asFile = (text: string, name: string): File =>
  new File([text], name, { type: "text/calendar" });

function fileFor(about: About): File {
  const link = new URL("/app/", location.href).href;
  return asFile(calendarText({ ...about, nowMs: Date.now(), link }), "draft.ics");
}

const seasonFile = (entries: readonly CalendarEntry[]): File =>
  asFile(calendarFile(entries, Date.now()), "season-dates.ics");

/** Whether this browser can hand the file over at all. */
const canHand = (file: File): boolean => !onIphoneHomeScreen() || canShareFile(file);

function hand(file: File): void {
  // Not downloadFile there, even for a sheet that refuses the file: nothing would come of it.
  if (onIphoneHomeScreen()) void shareFile(file).catch(() => undefined);
  else downloadFile(file);
}

export const canAdd = (about: About): boolean => canHand(fileFor(about));
export const add = (about: About): void => hand(fileFor(about));

export const canAddAll = (entries: readonly CalendarEntry[]): boolean =>
  canHand(seasonFile(entries));
export const addAll = (entries: readonly CalendarEntry[]): void => hand(seasonFile(entries));
