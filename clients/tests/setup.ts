/** A page with no key waits to hear who is signed in before drawing. Tests of the pages
 * start past that; the sign-in tests call `forgetAccountProbe` to get it back. */
import { configure } from "@testing-library/preact";
import { beforeEach, expect, vi } from "vitest";

import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";

interface HappyDom {
  settings: { fetch: { interceptor: import("happy-dom").IFetchInterceptor | null } };
}

// Work that waits for a paint starts at once: nothing is painted here. Its own test
// (after-paint.test.tsx) uses the real one.
vi.mock("../src/ui/after-paint", () => ({
  afterPaint: (next: () => void) => {
    next();
    return () => undefined;
  },
}));

// `waitFor` and `findBy` give up after one second by default. A page part loaded on first use
// takes longer than that on a busy machine, so they wait five (a test still has ten).
configure({ asyncUtilTimeout: 5_000 });

// No test reaches a network (#2422). What the window asks for by itself, `fetch` included, is
// refused a turn later with the address in the message; a test that sets its own `fetch` never
// gets here. A file without a window has only Node's, refused the same way, except in the
// files below, which start a real server on this computer.
const OWN_SERVER = ["serve.test.ts"];
const refused = (url: string): Error => new TypeError(`Tests have no network: ${url}`);
if (typeof window === "undefined") {
  const file = expect.getState().testPath?.split(/[\\/]/).at(-1) ?? "";
  const real = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    const url = new URL(input instanceof Request ? input.url : input);
    if (OWN_SERVER.includes(file) && url.hostname === "127.0.0.1") return real(input, init);
    await Promise.resolve();
    throw refused(url.href);
  };
} else {
  (window as unknown as { happyDOM: HappyDom }).happyDOM.settings.fetch.interceptor = {
    beforeAsyncRequest: async ({ request }) => {
      await Promise.resolve();
      throw refused(request.url);
    },
    beforeSyncRequest: ({ request }) => {
      throw refused(request.url);
    },
  };
}

beforeEach(() => {
  forgetAccountProbe();
  skipAccountWait();
});
