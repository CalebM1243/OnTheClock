/** The draft as a calendar file (#2339): an .ics with one event that an iPhone, Android,
 * Google Calendar and Outlook open. Pure. */

export interface DraftEvent {
  /** The league's name. */
  readonly name: string;
  /** Which league and site, so adding it again replaces the event. */
  readonly league: string;
  readonly startMs: number;
  /** When the file is made. */
  readonly nowMs: number;
  /** The Draft page's address. */
  readonly link: string;
}

const LENGTH_MS = 3 * 3600 * 1000;
/** The most bytes on one line, its leading space counted. */
const LINE = 75;

/** 20270829T190000Z */
function utc(ms: number): string {
  return new Date(ms).toISOString().replace(/[-:]|\.\d{3}/g, "");
}

function text(value: string): string {
  return value
    .replace(/\\/g, "\\\\")
    .replace(/;/g, "\\;")
    .replace(/,/g, "\\,")
    .replace(/\r\n|\r|\n/g, "\\n");
}

/** Long lines go on over the next ones, each starting with a space; no character is cut. */
function folded(line: string): string {
  const bytes = new TextEncoder();
  const out: string[] = [];
  let part = "";
  let size = 0;
  for (const char of line) {
    const more = bytes.encode(char).length;
    if (size + more > LINE) {
      out.push(part);
      part = " ";
      size = 1;
    }
    part += char;
    size += more;
  }
  out.push(part);
  return out.join("\r\n");
}

export function calendarText(event: DraftEvent): string {
  const season = new Date(event.startMs).getUTCFullYear();
  const summary = `${event.name} draft`;
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Handcuff//Draft//EN",
    "BEGIN:VEVENT",
    `UID:draft-${event.league}-${String(season)}@handcuff`,
    `SEQUENCE:${String(Math.floor(event.nowMs / 60_000))}`,
    `DTSTAMP:${utc(event.nowMs)}`,
    `DTSTART:${utc(event.startMs)}`,
    `DTEND:${utc(event.startMs + LENGTH_MS)}`,
    `SUMMARY:${text(summary)}`,
    `DESCRIPTION:${text(`Your draft page: ${event.link}`)}`,
    "BEGIN:VALARM",
    "ACTION:DISPLAY",
    `DESCRIPTION:${text(summary)}`,
    "TRIGGER:-PT1H",
    "END:VALARM",
    "END:VEVENT",
    "END:VCALENDAR",
    "",
  ]
    .map(folded)
    .join("\r\n");
}
