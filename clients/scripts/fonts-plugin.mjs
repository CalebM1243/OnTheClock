// A Vite plugin for the dashboard build: the headline font, Barlow Condensed (SIL Open
// Font License, public/fonts/OFL.txt), shipped by us and cut to the Latin letters,
// digits and signs the pages use. Every page gets the two faces, a fallback cut to a
// similar width (so the arrival of the font moves nothing), and a preload of the bold
// one. The addresses are relative to the page, so they work wherever the folder sits.
// A new cut gets a new file name (-v2), since the server caches these for a year.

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
    // The words of Google's sign-in button, in Google's font (SIL Open Font License,
    // public/fonts/OFL-google-sans.txt), cut to those words (ui/GoogleButton.tsx). Fetched
    // only by a page that shows the button.
    const google = `@font-face{font-family:"Google Sans Signin";font-style:normal;font-weight:500;font-display:swap;src:url(${base}google-sans-500-signin-v1.woff2) format("woff2")}`;
    return (
        `<link rel="preload" as="font" type="font/woff2" crossorigin href="${base}${FILES[700]}">\n` +
        `<style>${faces}${fallback}${google}</style>`
    );
}

export function withFonts(html, path) {
    return html.replace("</head>", `${fontTags(path)}\n</head>`);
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
