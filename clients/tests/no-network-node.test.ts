// @vitest-environment node
/** A file without a window has no network either (tests/setup.ts). */
import { expect, it } from "vitest";

it("refuses Node's fetch, this computer included", async () => {
  for (const address of ["https://nowhere.test/thing", "http://127.0.0.1:9/thing"])
    await expect(fetch(address)).rejects.toThrow(`Tests have no network: ${address}`);
});
