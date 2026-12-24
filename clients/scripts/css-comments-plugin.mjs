// Leaves the comments out of the style sheets the pages carry: they sit in template
// strings (styles.ts, base.ts), which the minifier must not touch.
export function cssCommentsPlugin() {
    return {
        name: "css-comments",
        enforce: "pre",
        transform(code, id) {
            if (!/[/\\]src[/\\].*(styles|base)\.ts$/.test(id)) return null;
            return { code: code.replace(/\/\*[\s\S]*?\*\/\n?/g, ""), map: null };
        },
    };
}
