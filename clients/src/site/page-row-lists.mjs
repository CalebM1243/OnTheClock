// The pages' facts as the short rows the pages carry (src/site/page-rows.ts): one list each
// for the menu, site search and the report names, so a page only ships the list it reads.
// Pure, for the build and for the source alike.

const addressOfFolder = (folder) => (folder === "" ? "/app/" : `/app/${folder}/`);

/** `[folder, label, section]` of the menu's pages, in its order; `""` for one outside the
 * menu's sections. */
export const menuRows = (pages) =>
    pages
        .filter((p) => p.menu !== null)
        .sort((a, b) => a.menu.order - b.menu.order)
        .map((p) => [p.folder, p.menu.label ?? p.label, p.menu.section ?? ""]);

/** `[address, label]` of the footer's links, in its order. Contact is a part of the privacy
 * page, not a page of its own. */
export const footerRows = (pages) =>
    [
        ...pages
            .filter((p) => p.footer !== null)
            .map((p) => [p.footer.order, addressOfFolder(p.folder), p.label]),
        [45, "/app/privacy/#contact", "Contact"],
    ]
        .sort((a, b) => a[0] - b[0])
        .map(([, href, label]) => [href, label]);

/** `[folder, label, where, icon, words]` of the pages site search lists, in its order. */
export const searchRows = (pages) =>
    pages
        .filter((p) => p.search !== null)
        .sort((a, b) => a.search.order - b.search.order)
        .map((p) => [
            p.folder,
            p.search.label ?? p.label,
            p.search.where ?? "Page",
            p.search.icon,
            p.search.words,
        ]);

/** `[folder, label, group, question, icon, date added, open signed out, inside another]` of
 * the pages on Everything. One inside another (`opens`) is found and pinned, not listed. */
export const everythingRows = (pages) =>
    pages
        .filter((p) => p.everything !== null)
        .map((p) => [
            p.folder,
            p.label,
            p.everything.group,
            p.everything.line,
            p.everything.icon ?? p.search?.icon ?? "circle",
            p.everything.added ?? "",
            p.open === true,
            p.opens !== undefined,
        ]);

/** `[address, label, related]` of every page: what "See also" offers at its foot. */
export const relatedRows = (pages) => {
    // "See also" never offers an address that only sends the visitor on (`opens`).
    const onward = new Set(
        pages.filter((p) => p.opens !== undefined).map((p) => addressOfFolder(p.folder)),
    );
    return pages.map((p) => [
        addressOfFolder(p.folder),
        p.label,
        (p.related ?? []).filter((a) => !onward.has(a)),
    ]);
};

/** `[folder, name]`: what a problem report calls each page. */
export const reportRows = (pages) => pages.map((p) => [p.folder, p.report]);

/** `[address, label, question, icon, when, inside another]` of the pages with a tile under
 * More of the League page, in its order. One inside another shows only where it is pinned. */
export const moreRows = (pages) =>
    pages
        .filter((p) => p.more !== undefined)
        .sort((a, b) => a.more.order - b.more.order)
        .map((p) => [
            addressOfFolder(p.folder),
            p.label,
            p.everything?.line ?? "",
            p.everything?.icon ?? p.search?.icon ?? "circle",
            p.more.when,
            p.opens !== undefined,
        ]);
