// A Vite plugin for the dashboard build: draws a page's fixed content into its HTML, from
// data in the repository, so it reads without scripts. The page's script takes the same
// markup over (src/site/drawn.ts). The server can take the drawing out again for a page
// that is not open to everyone (backend api/drawn.py): the marks are for that.
import { resolve } from "node:path";

import { runnerImport } from "vite";

/** Each drawn page and the module whose `draw()` returns its markup, styles and data. */
export const DRAWN = {
    "/strategies/index.html": "strategies/draw.tsx",
    "/handcuffs/index.html": "handcuffs/draw.tsx",
    "/guillotine/index.html": "guillotine/draw.tsx",
    "/team-names/index.html": "teamnames/draw.tsx",
    "/try/index.html": "try/draw.tsx",
};

export const START = "<!--drawn-->";
export const END = "<!--/drawn-->";

/** The page's `<main id="app">`, whatever stands in it. */
const APP = /<main id="app">.*?<\/main>/s;

/** The page with its drawing in place of the empty app, its styles and its data. */
export function withDrawing(html, { html: markup, css, data }) {
    // "<" can't appear, so nothing in the data can end its script tag.
    const json = JSON.stringify(data).replaceAll("<", "\\u003c");
    const app = `${START}<main id="app">${markup}</main>${END}`;
    const extra = `${START}<script type="application/json" id="ot-drawn">${json}</script>${END}`;
    return html
        .replace(APP, () => `${app}\n${extra}`)
        .replace("</head>", () => `<style id="ot-page-css">${css}</style>\n</head>`);
}

export async function drawing(path) {
    const file = resolve(import.meta.dirname, "../src", DRAWN[path]);
    const { module } = await runnerImport(file, {
        configFile: false,
        logLevel: "error",
        oxc: { jsx: { runtime: "automatic", importSource: "preact" } },
    });
    return module.draw();
}

export function drawnPagePlugin() {
    return {
        name: "ontheclock-drawn-page",
        transformIndexHtml: {
            order: "post",
            handler: async (html, context) =>
                context.path in DRAWN ? withDrawing(html, await drawing(context.path)) : html,
        },
    };
}
