/** A page with no key waits to hear who is signed in before drawing. Tests of the pages
 * start past that; the sign-in tests call `forgetAccountProbe` to get it back. */
import { beforeEach } from "vitest";

import { forgetAccountProbe, skipAccountWait } from "../src/site/account-probe";

beforeEach(() => {
  forgetAccountProbe();
  skipAccountWait();
});
