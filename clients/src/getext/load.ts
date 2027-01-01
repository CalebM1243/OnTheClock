/**
 * What the page /app/extension/ knows about the zip the server hands out: the small
 * `extension.json` next to it (version, size, SHA-256; written by
 * scripts/publish-extension.mjs when the image is built). No browser globals but the
 * ones passed in.
 */
export const EXTENSION_PAGE = "/app/extension/";
export const ZIP_NAME = "ontheclock-extension.zip";
/** What the saved file is called. The address above waits for the rename's later steps. */
export const DOWNLOAD_NAME = "handcuff-extension.zip";
export const INFO_NAME = "extension.json";

export interface ExtensionInfo {
  readonly version: string;
  readonly size: number;
  readonly sha256: string;
}

/** The info file's contents, or null for anything else (an HTML page, an older server). */
export function readInfo(body: unknown): ExtensionInfo | null {
  if (typeof body !== "object" || body === null) return null;
  const v = body as Record<string, unknown>;
  if (typeof v.version !== "string" || !/^\d+(\.\d+){1,3}$/.test(v.version)) return null;
  if (!Number.isInteger(v.size) || (v.size as number) <= 0) return null;
  if (typeof v.sha256 !== "string" || !/^[0-9a-f]{64}$/.test(v.sha256)) return null;
  return { version: v.version, size: v.size as number, sha256: v.sha256 };
}

export type InfoFetch = (url: string) => Promise<{ ok: boolean; json(): Promise<unknown> }>;

export async function loadInfo(fetchFn: InfoFetch): Promise<ExtensionInfo | null> {
  try {
    const reply = await fetchFn(`./${INFO_NAME}`);
    return reply.ok ? readInfo(await reply.json()) : null;
  } catch {
    return null;
  }
}

/** "1.2 MB" */
export function sizeText(bytes: number): string {
  return bytes < 1_000_000
    ? `${Math.max(1, Math.round(bytes / 1000))} KB`
    : `${(bytes / 1_000_000).toFixed(1)} MB`;
}

/** A phone or tablet: the extension needs a computer. */
export function isPhone(agent: string, coarse: boolean): boolean {
  return coarse || /Android|iPhone|iPad|iPod|Mobile/i.test(agent);
}

/** Safari or Firefox on a computer: the extension is for Chrome. Edge, Brave and Opera say
 * "Chrome/" and get nothing said, since whether it works in them was not tried. An iPad asks
 * as a Mac, so `phone` (from `isPhone`, which goes by touch) is asked first. */
export function needsChrome(agent: string, phone: boolean): boolean {
  if (phone) return false;
  if (/Firefox\//.test(agent)) return true;
  return /Version\//.test(agent) && /Safari\//.test(agent) && !/Chrom(e|ium)\//.test(agent);
}

export interface ShareDeps {
  readonly url: string;
  /** What is shared, for the share sheet (default: the extension). */
  readonly title?: string;
  readonly share?: ((data: { title: string; url: string }) => Promise<void>) | undefined;
  readonly copy?: ((text: string) => Promise<void>) | undefined;
  /** Where the link is to be opened, in words (default: "on your computer"). */
  readonly where?: string;
}

/** Offer the link through the browser's share sheet; copy it when there is none. Says
 * what happened, in words for the person. */
export async function shareLink(deps: ShareDeps): Promise<string> {
  if (deps.share !== undefined) {
    try {
      await deps.share({ title: deps.title ?? "Handcuff for Chrome", url: deps.url });
      return "Link shared.";
    } catch (error) {
      // Closing the share sheet is not a failure; anything else falls back to copying.
      if ((error as { name?: string } | null)?.name === "AbortError") return "";
    }
  }
  const where = deps.where ?? "on your computer";
  if (deps.copy !== undefined) {
    try {
      await deps.copy(deps.url);
      return `Link copied. Open it ${where}.`;
    } catch {
      // fall through
    }
  }
  return `Open this ${where}: ${deps.url}`;
}
