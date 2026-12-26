// A Vite plugin for the dashboard build: gives every page what a phone needs to add it to
// the home screen as the app (the manifest, the iPhone's icon and name, and the pictures
// an iPhone shows while the app opens), so it works from whichever page it was added from.
// The manifest's `start_url` still opens the League page.

/** iPhones that run iOS 17 or newer: width and height in points, held upright, and pixels
 * per point. scripts/icons.mjs draws one opening picture for each. */
export const SCREENS = [
    [375, 667, 2], // SE (2nd and 3rd generation)
    [375, 812, 3], // XS, 11 Pro, 12 mini, 13 mini
    [414, 896, 2], // XR, 11
    [414, 896, 3], // XS Max, 11 Pro Max
    [390, 844, 3], // 12, 13, 14, 16e, 17e
    [393, 852, 3], // 14 Pro, 15, 15 Pro, 16
    [402, 874, 3], // 16 Pro, 17, 17 Pro
    [420, 912, 3], // Air
    [428, 926, 3], // 12 and 13 Pro Max, 14 Plus
    [430, 932, 3], // 14 Pro Max, 15 Plus, 15 Pro Max, 16 Plus
    [440, 956, 3], // 16 Pro Max, 17 Pro Max
];

/** The phone's two settings: each has its own opening picture, in the color of the page that
 * follows it. */
export const SPLASH_MODES = ["dark", "light"];

/** The file of a screen's opening picture, under the built folder. */
export function splashName([width, height, ratio], mode = "dark") {
    const end = mode === "light" ? "-light" : "";
    return `splash/${width * ratio}x${height * ratio}${end}.png`;
}

/** The head's lines for a page `up` folders away from the built folder (like `../`). */
function tags(up) {
    const splash = SCREENS.flatMap((screen) =>
        SPLASH_MODES.map((mode) => {
            const [width, height, ratio] = screen;
            return (
                `<link rel="apple-touch-startup-image" href="${up}${splashName(screen, mode)}" ` +
                `media="(prefers-color-scheme:${mode}) and (device-width:${width}px) and ` +
                `(device-height:${height}px) and (-webkit-device-pixel-ratio:${ratio}) and ` +
                `(orientation:portrait)">`
            );
        }),
    );
    return [
        `<link rel="manifest" href="${up}manifest.webmanifest">`,
        `<link rel="apple-touch-icon" href="${up}icons/icon-180.png">`,
        // An iPhone shows the opening pictures only to a page that says this.
        `<meta name="apple-mobile-web-app-capable" content="yes">`,
        `<meta name="apple-mobile-web-app-title" content="Handcuff">`,
        ...splash,
    ].join("\n");
}

/** The page with those lines at the end of its head. `path`: like `/league/index.html`. */
export function withAppHead(html, path) {
    if (html.includes('rel="manifest"')) return html;
    const up = "../".repeat(path.split("/").filter(Boolean).length - 1) || "./";
    return html.replace("</head>", () => `${tags(up)}\n</head>`);
}

export function appHeadPlugin() {
    return {
        name: "ontheclock-app-head",
        transformIndexHtml: {
            // After Vite, which would otherwise try to bundle the pictures itself.
            order: "post",
            handler: (html, context) => withAppHead(html, context.path),
        },
    };
}
