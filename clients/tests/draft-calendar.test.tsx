/** The draft as a calendar file (#2339). Every league is made up. */
import { cleanup, fireEvent, render, screen } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import * as handOver from "../src/share/hand-over";
import { AddToCalendar } from "../src/site/AddToCalendar";
import { calendarText, type DraftEvent } from "../src/site/calendar-file";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  delete (navigator as { standalone?: boolean }).standalone;
});

const EVENT: DraftEvent = {
  name: "Office, friends",
  league: "sleeper-123",
  startMs: Date.UTC(2027, 7, 29, 19),
  nowMs: Date.UTC(2027, 7, 15, 12),
  link: "https://x.test/app/",
};

const bytes = (line: string): number => new TextEncoder().encode(line).length;

/** As a calendar reads it: the folded lines joined again. */
const lines = (file: string): string[] => file.replace(/\r\n /g, "").split("\r\n");

describe("the calendar file", () => {
  it("is one event, byte for byte", () => {
    expect(calendarText(EVENT)).toBe(
      [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Handcuff//Draft//EN",
        "BEGIN:VEVENT",
        "UID:draft-sleeper-123-2027@handcuff",
        `SEQUENCE:${String(EVENT.nowMs / 60_000)}`,
        "DTSTAMP:20270815T120000Z",
        "DTSTART:20270829T190000Z",
        "DTEND:20270829T220000Z",
        "SUMMARY:Office\\, friends draft",
        "DESCRIPTION:Your draft page: https://x.test/app/",
        "BEGIN:VALARM",
        "ACTION:DISPLAY",
        "DESCRIPTION:Office\\, friends draft",
        "TRIGGER:-PT1H",
        "END:VALARM",
        "END:VEVENT",
        "END:VCALENDAR",
        "",
      ].join("\r\n"),
    );
  });

  it("escapes what the format reads as its own", () => {
    const file = calendarText({ ...EVENT, name: "a;b\\c\nd" });
    expect(lines(file)).toContain("SUMMARY:a\\;b\\\\c\\nd draft");
  });

  it("folds a long name with emoji at 75 bytes, cutting no character", () => {
    const name = `${"\u{1F3C8}".repeat(10)}, ${"é".repeat(108)}`;
    const file = calendarText({ ...EVENT, name });
    for (const line of file.split("\r\n")) expect(bytes(line)).toBeLessThanOrEqual(75);
    expect(lines(file)).toContain(`SUMMARY:${"\u{1F3C8}".repeat(10)}\\, ${"é".repeat(108)} draft`);
  });

  it("keeps one UID when the date moves, with a later SEQUENCE", () => {
    const moved = lines(
      calendarText({ ...EVENT, startMs: EVENT.startMs + 86_400_000, nowMs: EVENT.nowMs + 60_000 }),
    );
    expect(moved).toContain("UID:draft-sleeper-123-2027@handcuff");
    expect(moved).toContain(`SEQUENCE:${String(EVENT.nowMs / 60_000 + 1)}`);
  });
});

const button = () => screen.queryByRole("button", { name: "Add to calendar" });
const draw = () => render(<AddToCalendar name="Office" league="espn-1" startMs={EVENT.startMs} />);
/** The code behind the button is read apart. */
const ready = async (): Promise<void> => {
  await import("../src/site/calendar-add");
  await new Promise((done) => setTimeout(done, 20));
};

describe("the button", () => {
  it("downloads the file", async () => {
    const download = vi.spyOn(handOver, "downloadFile").mockImplementation(() => undefined);
    draw();
    await ready();
    fireEvent.click(button() as HTMLElement);
    expect(download.mock.calls[0]?.[0].name).toBe("draft.ics");
  });

  it("shares it from an iPhone's home screen, and is not there where that can't", async () => {
    Object.assign(navigator, { standalone: true });
    const can = vi.spyOn(handOver, "canShareFile").mockReturnValue(true);
    const share = vi.spyOn(handOver, "shareFile").mockResolvedValue("shared");
    draw();
    await ready();
    fireEvent.click(button() as HTMLElement);
    expect(share).toHaveBeenCalledOnce();
    cleanup();
    can.mockReturnValue(false);
    draw();
    await ready();
    expect(button()).toBeNull();
  });
});
