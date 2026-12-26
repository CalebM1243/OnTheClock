/**
 * The site's headline font for the panel's headings. The panel sits on Sleeper's or ESPN's page, whose rules may refuse font addresses, so the worker reads the packed files and
 * the content script builds the faces from their bytes. No web_accessible_resources.
 */
import { setFontSource } from "../share/canvas";

export const CARD_FONT_MESSAGE = "card-font";
export const CARD_FONT_FILES = {
  "600": "fonts/barlow-condensed-600-v1.woff2",
  "700": "fonts/barlow-condensed-700-v1.woff2",
} as const;

export type CardFontBytes = Readonly<Record<string, string>>;

export async function readCardFonts(
  url: (path: string) => string,
  read: typeof fetch = fetch,
): Promise<CardFontBytes> {
  const out: Record<string, string> = {};
  for (const [weight, file] of Object.entries(CARD_FONT_FILES)) {
    const bytes = new Uint8Array(await (await read(url(file))).arrayBuffer());
    out[weight] = btoa(String.fromCharCode(...bytes));
  }
  return out;
}

export async function addCardFonts(bytes: CardFontBytes, fonts: FontFaceSet): Promise<void> {
  for (const [weight, text] of Object.entries(bytes)) {
    const data = Uint8Array.from(atob(text), (c) => c.charCodeAt(0));
    fonts.add(await new FontFace("Barlow Condensed", data, { weight }).load());
  }
}

/** Content scripts: the panel's headings ask the worker for the font once. Returns the asking; it never fails (the fallback font shows, and
 * the next to need it asks again). */
export function useCardFonts(): () => Promise<void> {
  let added: Promise<void> | null = null;
  const load = (): Promise<void> => {
    added ??= chrome.runtime
      .sendMessage<unknown, CardFontBytes | null>({ kind: CARD_FONT_MESSAGE })
      .then((bytes) => {
        if (bytes === null) throw new Error("no font");
        return addCardFonts(bytes, document.fonts);
      })
      .catch(() => {
        added = null;
      });
    return added;
  };
  setFontSource(load); // the draft grade's share card (#1181) draws with it too
  return load;
}
