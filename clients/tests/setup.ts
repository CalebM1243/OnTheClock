/** A page with no key waits to hear who is signed in before drawing. Tests of the pages
 * start past that; the sign-in tests call `forgetAccountProbe` to get it back. */
import { configure } from "@testing-library/preact";
import { options } from "preact";
import { afterAll, beforeEach, expect, vi } from "vitest";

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

// Test files share a worker, each with a window of its own, but the window's classes and
// Preact are one for all of them (vitest.config.ts). What a file puts on a class is taken
// off again after it:
// (A file may ask for no window at all.)
const page: object = typeof window === "undefined" ? {} : window;
const classes = Object.getOwnPropertyNames(page)
  .filter((name) =>
    /^(EventTarget|Node|Element|Document|(HTML|SVG)\w*(Element|Document))$/.test(name),
  )
  .flatMap((name) => {
    const found = (page as Record<string, { prototype?: object }>)[name]?.prototype;
    return found === undefined ? [] : [found];
  });
const asFound = classes.map((proto) => [proto, Object.getOwnPropertyDescriptors(proto)] as const);
afterAll(() => {
  for (const [proto, before] of asFound) {
    for (const key of Reflect.ownKeys(proto)) {
      if (!Object.hasOwn(before, key)) Reflect.deleteProperty(proto, key);
    }
    for (const key of Reflect.ownKeys(before)) {
      const was = before[key as string];
      if (was?.configurable === true) Object.defineProperty(proto, key, was);
    }
  }
});

// What an earlier file left waiting for a frame or a microtask of its own window never
// comes, and Preact would wait behind it for good. It asks again when these are other
// functions than last time, so each file sets its own, doing what Preact does without them.
options.debounceRendering = (draw) => queueMicrotask(draw);
options.requestAnimationFrame = (run) => {
  let ran = false;
  let frame = 0; // a test may run the frame at once, before the line below is done
  const once = (): void => {
    if (ran) return;
    ran = true;
    clearTimeout(late);
    cancelAnimationFrame(frame);
    run();
  };
  const late = setTimeout(once, 35);
  frame = requestAnimationFrame(once);
};

// A file that sets its time zone keeps it to itself: the next file in the worker would
// otherwise count its days there.
const zone = process.env.TZ;
afterAll(() => {
  if (zone === undefined) delete process.env.TZ;
  else process.env.TZ = zone;
});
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
  // What one test left in the tab (a half-made trade) is not the next one's.
  if (typeof sessionStorage !== "undefined") sessionStorage.clear();
  forgetAccountProbe();
  skipAccountWait();
  // Lists keep their choices for the tab (keep-choice.ts): the next test starts at none.
  if (typeof sessionStorage !== "undefined") sessionStorage.clear();
  // A page keeps its tab and choices in the address: the next test starts at none.
  if (typeof window !== "undefined" && (location.hash !== "" || location.search !== "")) {
    history.replaceState(null, "", location.pathname);
  }
});
