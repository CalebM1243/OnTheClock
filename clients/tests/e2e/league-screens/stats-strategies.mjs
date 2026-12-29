export default function screens() {
    const list = [];
    for (const path of ["/stats/", "/strategies/"])
        list.push({
            name: path.replaceAll("/", ""),
            path,
            extremes: false,
            act: (page) => page.locator(".ots-frame h2").first().waitFor(),
        });
    return list;
}
