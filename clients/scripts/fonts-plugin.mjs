// A Vite plugin for the dashboard build: the headline font, Barlow Condensed (SIL Open
// Font License, public/fonts/OFL.txt), shipped by us and cut to the Latin letters,
// digits and signs the pages use. Every page gets the two faces, a fallback cut to a
// similar width (so the arrival of the font moves nothing), and a preload of the bold
// one. The addresses are relative to the page, so they work wherever the folder sits.
// A new cut gets a new file name (-v2), since the server caches these for a year.

/** Only the letters in the pages' titles (`TITLE_LETTERS`), a quarter of the bold face's size:
 * the drawn first screen's title waits for this one. Cut from the bold file with fonttools:
 * `pyftsubset barlow-condensed-700-v1.woff2 --text=<letters> --flavor=woff2
 * --layout-features=kern --no-hinting`. tests/fonts.test.ts says when a title needs a new cut. */
export const TITLE_LETTERS = " '.ABCDHKLMPSTWYacdefghiklmnoprstuvwy";
export const TITLE_LETTERS = " '.ABCDGHKLMPSTWYacdefghiklmnoprstuvwy";
const TITLE_FILE = "barlow-condensed-title-v2.woff2";
export const TITLE_LETTERS = " '.ABCDGHKLMPRSTWYacdefghiklmnoprstuvwy";
const TITLE_FILE = "barlow-condensed-title-v3.woff2";
const FILES = { 600: "barlow-condensed-600-v1.woff2", 700: "barlow-condensed-700-v1.woff2" };

/** The page's way back to the built folder's root, like `../` from `/league/index.html`. */
const up = (path) => "../".repeat(path.split("/").filter(Boolean).length - 1) || "./";

export function fontTags(path) {
    const base = `${up(path)}fonts/`;
    const faces = Object.entries(FILES)
        .map(
            ([weight, file]) =>
                `@font-face{font-family:"Barlow Condensed";font-style:normal;font-weight:${weight};font-display:swap;src:url(${base}${file}) format("woff2")}`,
        )
        .join("");
    // The device's own face, narrowed, with Barlow's line height (ascent 100%, descent 20%,
    // divided by the size adjustment, which scales them too).
    const fallback =
        '@font-face{font-family:"Barlow Condensed Fallback";src:local("Arial"),local("Roboto"),local("Helvetica Neue"),local("Liberation Sans");size-adjust:80%;ascent-override:125%;descent-override:25%;line-gap-override:0%}';
    // The drawn first screen's titles wait for the font, unseen, for up to three seconds: a
    // title that changes its shape is worse than one that comes a moment later. The app's own
    // text never waits.
    const first = `@font-face{font-family:"Barlow First";font-style:normal;font-weight:700;font-display:block;src:url(${base}${TITLE_FILE}) format("woff2")}`;
    // The words of Google's sign-in button, in Google's font (SIL Open Font License,
    // public/fonts/OFL-google-sans.txt), cut to those words (ui/GoogleButton.tsx). Fetched
    // only by a page that shows the button.
    const google = `@font-face{font-family:"Google Sans Signin";font-style:normal;font-weight:500;font-display:swap;src:url(${base}google-sans-500-signin-v1.woff2) format("woff2")}`;
    return `<style>${faces}${first}${fallback}${google}</style>`;
}

/** Asked for before the page's code, the title's letters first. */
export function fontPreload(path) {
    return [TITLE_FILE, FILES[700]]
        .map(
            (file) =>
                `<link rel="preload" as="font" type="font/woff2" fetchpriority="high" crossorigin href="${up(path)}fonts/${file}">`,
        )
        .join("\n");
}

export function withFonts(html, path) {
    const charset = /<meta charset[^>]*>/i;
    const early = charset.test(html)
        ? html.replace(charset, (tag) => `${tag}\n${fontPreload(path)}`)
        : html.replace("<head>", `<head>\n${fontPreload(path)}`);
    return early.replace("</head>", `${fontTags(path)}\n</head>`);
}

export function fontsPlugin() {
    return {
        name: "ontheclock-fonts",
        transformIndexHtml: {
            order: "post",
            handler: (html, context) => withFonts(html, context.path),
        },
    };
}
