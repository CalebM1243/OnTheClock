// @vitest-environment happy-dom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it } from "vitest";

import type { PushBrowser } from "../src/league/phone-alerts";
import {
  DRAFT_LABEL,
  DraftReminder,
  IPHONE_FIRST,
  IPHONE_HOW,
  PHONE_REFUSED,
} from "../src/site/DraftReminder";

const device = { endpoint: "https://fcm.googleapis.com/x", keys: { p256dh: "p", auth: "a" } };
const phone = (over: Partial<PushBrowser> = {}): PushBrowser => ({
  ios: false,
  installed: false,
  supported: true,
  blocked: () => false,
  current: () => Promise.resolve(null),
  subscribe: () => Promise.resolve(device),
  onTestArrived: () => () => undefined,
  unsubscribe: () => Promise.resolve(),
  ...over,
});

function show(browser: PushBrowser, available = true, kept = true) {
  const sent: { path: string; body: unknown }[] = [];
  const fetch = (url: string, init: { method?: string; body?: string }) => {
    if (init.method === "POST") sent.push({ path: url, body: JSON.parse(init.body ?? "null") });
    const answer = { available, publicKey: "key", draftReminders: !kept, kept };
    return Promise.resolve({ status: 200, json: () => Promise.resolve(answer) });
  };
  const storage = { getItem: () => "casey", setItem: () => {}, removeItem: () => {} };
  render(<DraftReminder serverUrl="" token="" fetch={fetch} storage={storage} browser={browser} />);
  return sent;
}

afterEach(cleanup);

describe("Remind me before my drafts, in the Get ready list", () => {
  it("turns this phone on and then the reminders, in one tap", async () => {
    const sent = show(phone());
    const box = await waitFor(() => screen.getByLabelText<HTMLInputElement>(DRAFT_LABEL));
    expect(box.checked).toBe(false);
    fireEvent.click(box);
    await waitFor(() => expect(sent.length).toBe(2));
    expect(sent[0]).toEqual({ path: "/api/v1/alerts/devices", body: device });
    expect(sent[1]?.path).toBe("/api/v1/alerts/drafts");
    expect(sent[1]?.body).toMatchObject({ on: true, username: "casey" });
    await waitFor(() => expect(box.checked).toBe(true));
  });

  it("is unticked on a phone the server no longer keeps, and opening saves nothing", async () => {
    const sent = show(phone({ current: () => Promise.resolve(device) }), true, false);
    const box = await waitFor(() => screen.getByLabelText<HTMLInputElement>(DRAFT_LABEL));
    expect(box.checked).toBe(false);
    expect(sent.map((s) => s.path)).toEqual(["/api/v1/alerts/devices/check"]);
  });

  it("says so when the browser refuses", async () => {
    const sent = show(phone({ subscribe: () => Promise.resolve(null) }));
    fireEvent.click(await waitFor(() => screen.getByLabelText(DRAFT_LABEL)));
    await waitFor(() => expect(screen.getByText(PHONE_REFUSED)).toBeTruthy());
    expect(sent).toEqual([]);
  });

  it("asks an iPhone to add the app first", async () => {
    show(phone({ ios: true, supported: false }));
    await screen.findByText(IPHONE_FIRST, { exact: false });
    // The Lineup tab is closed before a draft, so the steps are the Guide's.
    expect(screen.getByRole("link", { name: IPHONE_HOW }).getAttribute("href")).toBe(
      "/app/guide/#add-to-phone",
    );
    expect(screen.queryByRole("checkbox")).toBeNull();
  });

  it("shows nothing where the server has no alerts", async () => {
    show(phone(), false);
    await new Promise((done) => setTimeout(done, 20));
    expect(screen.queryByRole("checkbox")).toBeNull();
  });
});
