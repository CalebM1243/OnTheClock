/** A page with no key waits to hear who is signed in before drawing. Tests of the pages
 * start past that; the sign-in tests call `forgetAccountProbe` to get it back. */
import { beforeEach, vi } from "vitest";

import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";

// Work that waits for a paint starts at once: nothing is painted here. Its own test
// (after-paint.test.tsx) uses the real one.
vi.mock("../src/ui/after-paint", () => ({
  afterPaint: (next: () => void) => {
    next();
    return () => undefined;
  },
}));

beforeEach(() => {
  forgetAccountProbe();
  skipAccountWait();
});
