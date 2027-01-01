/** A page opened inside another app, where Google refuses the sign-in (issue #1704). */
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { inApp } from "../src/site/in-app";
import { GoogleOrKey } from "../src/site/KeyForm";

const IPHONE = "Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15";
const ANDROID = "Mozilla/5.0 (Linux; Android 14; Pixel 8";
const CHROME = "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/129.0.0.0";

const INSTAGRAM = `${IPHONE} (KHTML, like Gecko) Mobile/15E148 Instagram 350.1.0.0 (iPhone14,5)`;
const HOME_SCREEN = `${IPHONE} (KHTML, like Gecko) Mobile/15E148`;
const SAFARI = `${IPHONE} (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1`;

const OTHER_APPS = [
  ["Instagram", INSTAGRAM],
  ["Facebook on an iPhone", `${IPHONE} Mobile/15E148 [FBAN/FBIOS;FBAV/480.0]`],
  ["Facebook on Android", `${ANDROID}; wv) ${CHROME} Mobile Safari/537.36 [FB_IAB/FB4A;FBAV/480]`],
  ["an Android web view", `${ANDROID} Build/AP2A; wv) ${CHROME} Mobile Safari/537.36`],
  ["an app's web view on an iPhone", HOME_SCREEN],
  ["TikTok", `${ANDROID}) ${CHROME} Mobile Safari/537.36 musical_ly_2023 BytedanceWebview`],
  ["X", `${IPHONE} (KHTML, like Gecko) Mobile/15E148 Twitter for iPhone/10.5`],
] as const;

const BROWSERS = [
  ["Safari on an iPhone", SAFARI],
  ["Chrome on an iPhone", `${IPHONE} (KHTML, like Gecko) CriOS/129.0 Mobile/15E148 Safari/604.1`],
  ["Firefox on an iPhone", `${IPHONE} (KHTML, like Gecko) FxiOS/130.0 Mobile/15E148 Safari/605.1`],
  ["Edge on an iPhone", `${IPHONE} (KHTML, like Gecko) EdgiOS/129.0 Mobile/15E148 Safari/604.1`],
  ["Chrome on Android", `${ANDROID}) ${CHROME} Mobile Safari/537.36`],
  ["Chrome on a desktop", `Mozilla/5.0 (Windows NT 10.0; Win64; x64) ${CHROME} Safari/537.36`],
] as const;

describe("inApp", () => {
  it.each(OTHER_APPS)("is true for %s", (_, agent) => expect(inApp(agent, false)).toBe(true));
  it.each(BROWSERS)("is false for %s", (_, agent) => expect(inApp(agent, false)).toBe(false));
  it("is false for the app on an iPhone's home screen, which says no Safari/ either", () => {
    expect(inApp(HOME_SCREEN, true)).toBe(false);
  });
});

const HREF = "/auth/google/start?next=%2Fapp%2Fleague%2F";

function opened(agent: string, clipboard?: { writeText: (text: string) => Promise<void> }): void {
  vi.stubGlobal("navigator", { userAgent: agent, clipboard });
}

beforeEach(() => history.replaceState(null, "", "/app/league/?from=reddit"));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Google's button", () => {
  const draw = () =>
    render(
      <GoogleOrKey href={HREF}>
        <p>the key field</p>
      </GoogleOrKey>,
    );
  const copyButton = () => screen.findByRole("button", { name: "Copy the link" });

  it("is as it was in a browser", () => {
    opened(SAFARI);
    draw();
    const link = screen.getByRole("link", { name: "Sign in with Google" });
    expect(link.getAttribute("href")).toBe(HREF);
    expect(screen.queryByText(/in your browser/)).toBeNull();
  });

  it("is as it was on the home screen", () => {
    vi.stubGlobal("navigator", { userAgent: HOME_SCREEN, standalone: true });
    draw();
    expect(screen.getByRole("link", { name: "Sign in with Google" })).toBeTruthy();
  });

  it("inside another app says to use a browser, and still offers to sign in", async () => {
    opened(INSTAGRAM);
    draw();
    expect(await screen.findByText("Open this page in your browser to sign in")).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Sign in with Google" })).toBeNull();
    const anyway = screen.getByRole("link", { name: "Try signing in anyway" });
    expect(anyway.getAttribute("href")).toBe(HREF);
  });

  it("copies this page's address", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    opened(INSTAGRAM, { writeText });
    draw();
    const button = await copyButton();
    history.replaceState(null, "", "/app/league/?from=reddit#trades");
    fireEvent.click(button);
    expect(writeText).toHaveBeenCalledWith(location.href);
    expect(location.href).toContain("/app/league/?from=reddit");
    expect(await screen.findByText("Copied. Paste it in Safari or Chrome.")).toBeTruthy();
  });

  it.each([
    ["refused", { writeText: () => Promise.reject(new Error("no")) }],
    ["missing", undefined],
  ])("shows the address when copying is %s", async (_, clipboard) => {
    opened(INSTAGRAM, clipboard);
    draw();
    fireEvent.click(await copyButton());
    await waitFor(() => expect(screen.getByText(location.href)).toBeTruthy());
  });
});
