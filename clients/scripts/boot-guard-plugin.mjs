// A Vite plugin for the dashboard build: gives every page that starts from `<main
// id="app">` a first screen that is never blank. Until the app starts (and replaces it) the
// page says "Opening Handcuff…", and after 8 seconds "This is taking long" with a
// Reload link; public/boot-guard.js (async, so a hanging guard can't block the page) reloads the page when a script is lost. No inline
// script (the content security policy has none): the delay is a CSS animation.

const EMPTY_APP = '<main id="app"></main>';

// The page behind the box has the same color (else the browser's white 8 px margin frames
// it). :where() weighs nothing, so the app's own styles always win once it has started.
export const BOOT_CSS = `<style>
:where(html,body){margin:0;background:#1a1210}
@media(prefers-color-scheme:light){:where(:root:not([data-theme=dark])),:where(:root:not([data-theme=dark]) body){background:#f5efe3}}
:where(:root[data-theme=light]),:where(:root[data-theme=light] body){background:#f5efe3}
.otc-boot{display:block;box-sizing:border-box;min-height:100vh;padding:max(24px,env(safe-area-inset-top)) max(24px,env(safe-area-inset-right)) max(24px,env(safe-area-inset-bottom)) max(24px,env(safe-area-inset-left));background:#1a1210;color:#f8f1e6;font:16px/1.5 system-ui,-apple-system,sans-serif}
@media(prefers-color-scheme:light){:root:not([data-theme=dark]) .otc-boot{background:#f5efe3;color:#2a1911}}
:root[data-theme=light] .otc-boot{background:#f5efe3;color:#2a1911}
.otc-boot:not(:only-child){display:none}
.otc-boot-first,.otc-boot-slow p{margin:0 0 12px}
.otc-boot-first,.otc-boot-slow{opacity:0;visibility:hidden;animation:otc-boot-show 0s forwards}
.otc-boot-first{animation-delay:1s}
.otc-boot-slow{animation-delay:8s}
.otc-boot-slow a{display:inline-block;padding:12px 20px;border-radius:8px;background:#ffb224;color:#1f1204;font-weight:600;text-decoration:none}
@keyframes otc-boot-show{to{opacity:1;visibility:visible}}
</style>`;

// A tag of its own, so the app never takes the placeholder over as one of its own <div>s
// (Preact re-uses what it finds in the page): it is removed whole.
export const BOOT_APP =
    '<main id="app"><otc-boot class="otc-boot" data-boot>' +
    '<p class="otc-boot-first" role="status">Opening Handcuff…</p>' +
    '<div class="otc-boot-slow"><p>This is taking long. Your signal may be weak.</p>' +
    '<a href="" data-boot-reload>Reload</a></div></otc-boot></main>';

/**
 * The page with the placeholder and the guard script. `path`: where the page sits in the
 * built folder, like `/league/index.html`. A page without an app (static text) is left as is.
 */
export function withBootGuard(html, path) {
    if (!html.includes(EMPTY_APP)) return html;
    const up = "../".repeat(path.split("/").filter(Boolean).length - 1) || "./";
    // Says both modes exist, so the browser's own first frame isn't white in dark mode.
    const guard = `<meta name="color-scheme" content="light dark">\n<script async src="${up}boot-guard.js"></script>`;
    const charset = /<meta charset[^>]*>/i;
    const first = charset.test(html)
        ? html.replace(charset, (tag) => `${tag}\n${guard}`)
        : html.replace("<head>", `<head>\n${guard}`);
    return first.replace("</head>", `${BOOT_CSS}\n</head>`).replace(EMPTY_APP, BOOT_APP);
}

export function bootGuardPlugin() {
    return {
        name: "ontheclock-boot-guard",
        transformIndexHtml: {
            // After Vite has rewritten the page's own script tags, so it leaves ours alone.
            order: "post",
            handler: (html, context) => withBootGuard(html, context.path),
        },
    };
}
