/**
 * No talk of invites once sign-up is open (#1479): each page that says who may join, with
 * sign-up open, by invite, full and unknown, and then every page's words at once.
 */
import { readFileSync } from "node:fs";
import { relative, resolve } from "node:path";

import { cleanup, render, screen, waitFor } from "@testing-library/preact";
import { afterEach, describe, expect, it, vi } from "vitest";

import { AccountApp } from "../src/account/AccountApp";
import type { AccountFetch } from "../src/account/load";
import type { AccountDataOut } from "../src/core/api.gen";
import { sayPresence } from "../src/core/presence";
import { accountWords } from "../src/dashboard/front/account-words";
import { forgetAccountProbe, probeAccount, type Signup } from "../src/site/account-probe";
import { KeyForm } from "../src/site/KeyForm";
import { SignInPage } from "../src/site/SignInGate";
import { visibleText, walk } from "./visible-text";

/** `GET /auth/me`; `null` is a server that can't be reached. */
function server(signup: Signup | null, google = true): void {
  forgetAccountProbe();
  vi.stubGlobal("fetch", () =>
    signup === null
      ? Promise.reject(new TypeError("offline"))
      : Promise.resolve(new Response(JSON.stringify({ google, signedIn: false, signup }))),
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  forgetAccountProbe();
});

const STATES: readonly (Signup | null)[] = ["open", "invite", "full", null];
const text = (): string => document.body.textContent ?? "";
const settle = async (): Promise<void> => {
  await probeAccount();
  await new Promise((done) => setTimeout(done, 20));
};

const DATA: AccountDataOut = {
  name: "jake",
  signIn: "google",
  email: "jake@example.com",
  createdAt: "2026-12-01T10:00:00Z",
  lastSeenAt: "2026-12-14T22:00:00Z",
  sessions: [],
  kept: [],
};

const account: AccountFetch = (url) =>
  Promise.resolve({
    status: 200,
    json: () =>
      Promise.resolve(
        url.includes("imports") ? [] : url.includes("alerts") ? { available: false } : DATA,
      ),
  });

describe("the account page's words on deleting", () => {
  it.each(STATES)("with sign-up %s", async (signup) => {
    server(signup);
    const storage = {
      getItem: () => JSON.stringify({ token: "otc_account-token-0123456789" }),
      setItem: () => undefined,
    };
    render(<AccountApp serverUrl="https://x.test" storage={storage} fetch={account} />);
    await screen.findByRole("heading", { name: "Delete your account and data" });
    await waitFor(() => expect(text()).toContain(accountWords(signup).deleting));
    await settle();
    expect(text()).toContain("It can't be undone.");
    expect(/invite/i.test(text())).toBe(signup === "invite");
    expect(text().includes("sign up again")).toBe(signup === "open");
  });
});

describe("the access-key form's words", () => {
  it.each(STATES)("with sign-up %s", async (signup) => {
    for (const google of [true, false]) {
      server(signup, google);
      render(<KeyForm wrongKey onKey={() => undefined} />);
      await settle();
      const words = accountWords(signup);
      // A server that can't be reached offers no Google sign-in.
      expect(text()).toContain(google && signup !== null ? words.signInFirst : words.keyOnly);
      expect(text()).toContain(words.askForKey);
      expect(/invite/i.test(text())).toBe(signup === "invite");
      cleanup();
    }
  });
});

describe("the sign-in screen", () => {
  it.each(STATES)("with sign-up %s", async (signup) => {
    server(signup);
    render(<SignInPage page="league" wrongKey onKey={() => undefined} />);
    await screen.findByLabelText("Access key");
    await settle();
    const { gate } = accountWords(signup);
    if (gate !== null) expect(text()).toContain(gate);
    expect(/invite/i.test(text())).toBe(signup === "invite");
  });
});

describe("a pick-maker change that is refused", () => {
  const say = (askForKey?: string) =>
    sayPresence(
      {
        fetch: () => Promise.resolve(new Response("{}", { status: 401 })),
        baseUrl: "https://x.test",
        token: "otc_x",
        setTimeout: () => 0,
        clearTimeout: () => undefined,
        ...(askForKey === undefined ? {} : { askForKey }),
      },
      "123",
      1,
      "auto",
    );

  it("names no inviter on a page", async () => {
    const result = await say(accountWords(null).askForKey);
    expect(result).toMatchObject({ ok: false });
    expect(JSON.stringify(result)).not.toMatch(/invite/i);
  });
});

/** Where "invite" may still stand in the source of a page. */
const ALLOWED: readonly RegExp[] = [
  // Words chosen by the server's answer, tested above and in front-page.test.tsx.
  /^dashboard\/front\/(account|sign-in)-words\.ts$/,
  // The extension's words, and its default for the line above: after 29 December.
  /^extension\/options(-logic)?\.(ts|html)$/,
  /^core\/presence\.ts$/,
  // Where Google sign-in isn't offered only an invited person has a key (front-page.test.tsx).
  /^dashboard\/front\/FrontPage\.tsx$/,
  // Not words: the shape of an answer.
  /\.gen\.ts$/,
];

describe("every page's words", () => {
  const src = resolve(import.meta.dirname, "../src");
  const found = walk(src, (name) => /\.(tsx?|html)$/.test(name)).flatMap((path) => {
    const file = relative(src, path);
    if (ALLOWED.some((a) => a.test(file))) return [];
    const words = path.endsWith(".html")
      ? [readFileSync(path, "utf8").replace(/<!--[\s\S]*?-->|<(script|style)[\s\S]*?<\/\1>/g, "")]
      : visibleText(path).map((v) => v.text);
    return (
      words
        .map((line) => line.replace(/\s+/g, " ").replace(/No invite needed|inviteRemoved/g, ""))
        // Shown on an invite-only server alone, after deleting (tested in account.test.tsx).
        .filter(
          (line) => !(file.endsWith("AccountApp.tsx") && line.includes("off the invite list")),
        )
        .filter((line) => /invit(e|ed|es|ation)\b/i.test(line))
        .map(
          (line) => `${file}: ${line.slice(Math.max(0, line.search(/invit/i) - 80)).slice(0, 160)}`,
        )
    );
  });

  it("say nothing of invites outside the words chosen by who may sign up", () => {
    expect(found).toEqual([]);
  });
});
