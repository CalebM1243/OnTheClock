import type {
    Browser,
    BrowserContext,
    BrowserContextOptions,
    LaunchOptions,
} from "playwright-core";

/** The engine named by OTC_ENGINE ("chromium" by default, or "webkit"). */
export function engineName(env?: Record<string, string | undefined>): "chromium" | "webkit";
/** Launch the browser for this run: see browser.mjs. */
export function launchBrowser(
    options?: LaunchOptions,
    env?: Record<string, string | undefined>,
): Promise<Browser>;
/** A context that keeps what it fetched between pages: see browser.mjs. */
export function contextWithStore(
    browser: Pick<Browser, "newContext">,
    settings?: BrowserContextOptions,
    env?: Record<string, string | undefined>,
    launch?: (folder: string, options: BrowserContextOptions) => Promise<BrowserContext>,
): Promise<BrowserContext>;
