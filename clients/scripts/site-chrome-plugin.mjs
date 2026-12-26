// A Vite plugin for the dashboard build: writes the app's header and footer into the plain
// HTML pages, from the same components every other page draws (src/site/chrome.tsx), in the
// places their two marks keep. They read without script.
import { resolve } from "node:path";

import { runnerImport } from "vite";

const PAGES = /^\/(guide|privacy|terms)\/index\.html$/;

export const HEAD_MARK = "<!--chrome:head-->";
export const FOOT_MARK = "<!--chrome:foot-->";

export async function chromeDrawing(name) {
    const { module } = await runnerImport(
        resolve(import.meta.dirname, "../src/site/chrome-draw.tsx"),
        {
            configFile: false,
            logLevel: "error",
            oxc: { jsx: { runtime: "automatic", importSource: "preact" } },
        },
    );
    return module.draw(name);
}

/** The page with the header and footer in their places, and their styles before its own. */
export function withChrome(html, name, { head, foot, css }) {
    const frame = (part, markup) =>
        `<div class="ots-frame ot-chrome ot-chrome-${part}" id="ot-chrome-${part}" data-page="${name}">${markup}</div>`;
    return html
        .replace(HEAD_MARK, () => frame("head", head))
        .replace(FOOT_MARK, () => frame("foot", foot))
        .replace("<style>", () => `<style>${css}</style>\n<style>`);
}

export function siteChromePlugin() {
    return {
        name: "ontheclock-site-chrome",
        transformIndexHtml: {
            // Before the static pages lose their comments, which are the marks here.
            order: "pre",
            handler: async (html, context) => {
                const name = PAGES.exec(context.path)?.[1];
                return name === undefined
                    ? html
                    : withChrome(html, name, await chromeDrawing(name));
            },
        },
    };
}
