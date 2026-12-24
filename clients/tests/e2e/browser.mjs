// The one place the browser checks launch a browser. OTC_ENGINE picks the engine:
// "chromium" (the default) or "webkit" (Safari's engine, which every browser on an iPhone
// uses). Only checks that work without the extension can run in WebKit: it has no
// extensions, and cannot go offline for an open live connection.
import { chromium, webkit } from "playwright-core";

/** The engine named by OTC_ENGINE; throws on a name that is not one of the two. */
export function engineName(env = process.env) {
    const name = env.OTC_ENGINE ?? "chromium";
    if (name !== "chromium" && name !== "webkit") {
        throw new Error(`OTC_ENGINE must be "chromium" or "webkit", not "${name}"`);
    }
    return name;
}

/**
 * Launch the browser for this run. OTC_CHROMIUM (a path) picks the Chromium to use and is
 * ignored for WebKit; `options` are passed on (Chromium-only ones are dropped for WebKit).
 */
export async function launchBrowser(options = {}, env = process.env) {
    const name = engineName(env);
    const { headless = true, ...rest } = options;
    const browser =
        name === "webkit"
            ? await webkit.launch({ headless })
            : await chromium.launch({
                  headless,
                  ...rest,
                  ...(env.OTC_CHROMIUM ? { executablePath: env.OTC_CHROMIUM } : {}),
              });
    // In the CI log this shows that a WebKit run really used WebKit.
    console.log(`engine: ${name} ${browser.version()}`);
    return browser;
}
