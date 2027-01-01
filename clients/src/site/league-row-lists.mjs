// The League pages under More, as each describes itself (src/league/pages/<page>.json), cut
// into the short lists the app's code reads: one each, so a script only carries what it
// reads. Pure, for the build and for the source alike.

/** The pages in the More list's order; the ones with no place of their own in it last, by
 * name. */
const inOrder = (pages) =>
    [...pages].sort(
        (a, b) => (a.order ?? Infinity) - (b.order ?? Infinity) || (a.key < b.key ? -1 : 1),
    );

/** `{ key: { id, label, needsOpponents? } }`: what is known before a page's code is. */
export const metaRows = (pages) =>
    Object.fromEntries(
        inOrder(pages).map((p) => [
            p.key,
            {
                id: p.id,
                label: p.label,
                ...(p.needsOpponents ? { needsOpponents: true } : {}),
            },
        ]),
    );

/** `[key, group, about, icon, on, section]`, in the More list's order. */
export const listRows = (pages) =>
    inOrder(pages).map((p) => [p.key, p.group, p.about, p.icon, p.on, p.section]);

/** `[id, label, icon, words, group, line]` of the pages site search lists, in its order. */
export const searchRows = (pages) =>
    pages
        .filter((p) => p.search !== null)
        .sort((a, b) => a.search.order - b.search.order)
        .map((p) => [p.id, p.label, p.search.icon, p.search.words, p.search.group, p.search.line]);

/** `{ key: "the standings" }`: each page as it reads after "We couldn't load ". */
export const whatRows = (pages) => Object.fromEntries(inOrder(pages).map((p) => [p.key, p.what]));

/** `{ key: sentence }`: what a page will show, in a league with no week played. */
export const beforeRows = (pages) =>
    Object.fromEntries(
        inOrder(pages)
            .filter((p) => p.before !== null)
            .map((p) => [p.key, p.before]),
    );

/** The ids an address may name. */
export const linkRows = (pages) =>
    inOrder(pages)
        .filter((p) => p.linked)
        .map((p) => p.id);

/** Every id, for the names a problem report may give. */
export const nameRows = (pages) => inOrder(pages).map((p) => p.id);

/** `{ id: addresses }`: what "See also" offers at the foot of each page that says. */
export const relatedRows = (pages) =>
    Object.fromEntries(inOrder(pages).flatMap((p) => (p.related ? [[p.id, p.related]] : [])));
