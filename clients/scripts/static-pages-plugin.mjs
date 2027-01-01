// A Vite plugin for the dashboard build: the guide, privacy and terms pages are plain HTML
// with their styles inside, written with indentation and notes. Both are sent to every
// phone, so the build removes the HTML comments and the spaces at the start of each line (not inside <pre> or
// <textarea>, where they are part of the text).

const STATIC_PAGES = new Set(["/guide/index.html", "/privacy/index.html", "/terms/index.html"]);

/** The page with no comments, no spaces at the start of lines and no blank lines. */
export function withoutIndent(html) {
    const keep = /(<(pre|textarea)\b[\s\S]*?<\/\2>)/gi;
    const saved = [];
    const masked = html.replace(keep, (block) => {
        saved.push(block);
        return `\uE000${saved.length - 1}\uE000`;
    });
    const flat = masked
        .replace(/<!--[\s\S]*?-->\n?/g, "")
        .replace(/<[a-z][^>]*>/gi, (tag) => tag.replace(/\s*\n\s*/g, " "))
        .replace(/^[ \t]+/gm, "")
        .replace(/\n{2,}/g, "\n");
    return flat.replace(/\uE000(\d+)\uE000/g, (_all, i) => saved[Number(i)]);
}

export function staticPagesPlugin() {
    return {
        name: "ontheclock-static-pages",
        transformIndexHtml: {
            order: "post",
            handler: (html, context) =>
                STATIC_PAGES.has(context.path) ? withoutIndent(html) : html,
        },
    };
}
