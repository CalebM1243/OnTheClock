/** The draft (#2339) and the season's dates (#2983) as a calendar file: an .ics that an
 * iPhone, Android, Google Calendar and Outlook open. Pure. */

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

const HOUR_MS = 3600 * 1000;
const DRAFT_MS = 3 * HOUR_MS;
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

/** One event of a file. */
export interface CalendarEntry {
  /** Steady, so adding the file again replaces the event. */
  readonly uid: string;
  readonly summary: string;
  readonly description: string;
  readonly startMs: number;
  /** A whole day (the reader's own) in place of a moment. */
  readonly allDay?: boolean;
  readonly lengthMs?: number;
  /** When to remind, as the file says it: `-PT1H`, `-P1D`. */
  readonly remind?: string | undefined;
}

/** 20270829, the reader's own day. */
function day(date: Date): string {
  const two = (n: number): string => String(n).padStart(2, "0");
  return `${String(date.getFullYear())}${two(date.getMonth() + 1)}${two(date.getDate())}`;
}

function times(entry: CalendarEntry): string[] {
  if (entry.allDay === true) {
    const next = new Date(entry.startMs);
    next.setDate(next.getDate() + 1);
    return [`DTSTART;VALUE=DATE:${day(new Date(entry.startMs))}`, `DTEND;VALUE=DATE:${day(next)}`];
  }
  return [
    `DTSTART:${utc(entry.startMs)}`,
    `DTEND:${utc(entry.startMs + (entry.lengthMs ?? HOUR_MS))}`,
  ];
}

function event(entry: CalendarEntry, nowMs: number): string[] {
  const alarm =
    entry.remind === undefined
      ? []
      : [
          "BEGIN:VALARM",
          "ACTION:DISPLAY",
          `DESCRIPTION:${text(entry.summary)}`,
          `TRIGGER:${entry.remind}`,
          "END:VALARM",
        ];
  return [
    "BEGIN:VEVENT",
    `UID:${entry.uid}`,
    `SEQUENCE:${String(Math.floor(nowMs / 60_000))}`,
    `DTSTAMP:${utc(nowMs)}`,
    ...times(entry),
    `SUMMARY:${text(entry.summary)}`,
    `DESCRIPTION:${text(entry.description)}`,
    ...alarm,
    "END:VEVENT",
  ];
}

export function calendarFile(entries: readonly CalendarEntry[], nowMs: number): string {
  return [
    "BEGIN:VCALENDAR",
    "VERSION:2.0",
    "PRODID:-//Handcuff//Draft//EN",
    ...entries.flatMap((entry) => event(entry, nowMs)),
    "END:VCALENDAR",
    "",
  ]
    .map(folded)
    .join("\r\n");
}

/** The id a draft's event keeps, from either button. */
export const draftUid = (league: string, startMs: number): string =>
  `draft-${league}-${String(new Date(startMs).getUTCFullYear())}@handcuff`;

export function draftEntry(draft: DraftEvent): CalendarEntry {
  return {
    uid: draftUid(draft.league, draft.startMs),
    summary: `${draft.name} draft`,
    description: `Your draft page: ${draft.link}`,
    startMs: draft.startMs,
    lengthMs: DRAFT_MS,
    remind: "-PT1H",
  };
}

export const calendarText = (draft: DraftEvent): string =>
  calendarFile([draftEntry(draft)], draft.nowMs);
