// A Vite plugin for the dashboard build: puts the tiny colour script (src/site/theme-init.js)
// inline, first in the head of every page, so the saved light or dark choice is on <html>
// before anything is drawn (no flash of the wrong colours). It has to be inline: a file
// that blocks the page can hang on a weak signal, and an async one arrives too late.
// The content security policy allows exactly this text by its SHA-256 hash (backend
// api/web.py, THEME_INIT_HASH); tests/theme-init.test.ts and the backend's test_web.py
// compare that hash with this file, so the two cannot drift apart unnoticed.
import { createHash } from "node:crypto";
import { readFileSync } from "node:fs";
import { resolve } from "node:path";

const FILE = resolve(import.meta.dirname, "../src/site/theme-init.js");

/** The script's exact text: what the browser hashes, with nothing around it. */
export function themeInitScript() {
    return readFileSync(FILE, "utf8").trim();
}

/** The `sha256-...` source for a content security policy. */
export function themeInitHash(script = themeInitScript()) {
    return `sha256-${createHash("sha256").update(script).digest("base64")}`;
}

/** The page with the script first in its head, right after the character set. */
export function withThemeInit(html) {
    const tag = `<script>${themeInitScript()}</script>`;
    const charset = /<meta charset[^>]*>/i;
    if (charset.test(html)) return html.replace(charset, (meta) => `${meta}\n${tag}`);
    return html.replace("<head>", `<head>\n${tag}`);
}

export function themeInitPlugin() {
    return {
        name: "ontheclock-theme-init",
        transformIndexHtml: {
            // After the other plugins, so nothing reshapes the script's text.
            order: "post",
            handler: (html) => withThemeInit(html),
        },
    };
}
