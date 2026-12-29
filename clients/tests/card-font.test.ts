/** The heading font in the draft rooms: asked for once, and again only after a failure. */
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { addCardFonts, readCardFonts, useCardFonts } from "../src/extension/card-font";

const BYTES = { "600": btoa("six"), "700": btoa("seven") };

describe("useCardFonts", () => {
  const add = vi.fn();
  const sendMessage = vi.fn();

  beforeEach(() => {
    vi.stubGlobal("chrome", { runtime: { sendMessage } });
    vi.stubGlobal(
      "FontFace",
      class {
        load(): Promise<this> {
          return Promise.resolve(this);
        }
      },
    );
    Object.defineProperty(document, "fonts", { configurable: true, value: { add } });
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    Reflect.deleteProperty(document, "fonts");
    vi.resetAllMocks();
  });

  it("asks the worker once, however many need the font", async () => {
    sendMessage.mockResolvedValue(BYTES);
    const load = useCardFonts();
    expect(sendMessage).not.toHaveBeenCalled();
    await Promise.all([load(), load()]);
    await load();
    expect(sendMessage).toHaveBeenCalledTimes(1);
    expect(add).toHaveBeenCalledTimes(2);
  });

  it("never fails, and asks again after the worker had no answer", async () => {
    sendMessage.mockResolvedValueOnce(null).mockRejectedValueOnce(new Error("asleep"));
    sendMessage.mockResolvedValue(BYTES);
    const load = useCardFonts();
    await expect(load()).resolves.toBeUndefined();
    await expect(load()).resolves.toBeUndefined();
    expect(add).not.toHaveBeenCalled();
    await load();
    expect(add).toHaveBeenCalledTimes(2);
  });
});

describe("the font's packed files", () => {
  it("is read from the packed files and added from its bytes", async () => {
    const asked: string[] = [];
    const bytes = await readCardFonts(
      (path) => `chrome-extension://x/${path}`,
      (url) => {
        asked.push(url as string);
        return Promise.resolve(new Response(new Uint8Array([1, 2, 3])));
      },
    );
    expect(asked).toEqual([
      "chrome-extension://x/fonts/barlow-condensed-600-v1.woff2",
      "chrome-extension://x/fonts/barlow-condensed-700-v1.woff2",
    ]);
    const made: [string, number[], string | undefined][] = [];
    vi.stubGlobal(
      "FontFace",
      class {
        constructor(family: string, data: Uint8Array, how: FontFaceDescriptors) {
          made.push([family, [...data], how.weight]);
        }
        load() {
          return Promise.resolve(this);
        }
      },
    );
    const add = vi.fn();
    await addCardFonts(bytes, { add } as unknown as FontFaceSet);
    expect(made).toEqual([
      ["Barlow Condensed", [1, 2, 3], "600"],
      ["Barlow Condensed", [1, 2, 3], "700"],
    ]);
    expect(add).toHaveBeenCalledTimes(2);
    vi.unstubAllGlobals();
  });
});
