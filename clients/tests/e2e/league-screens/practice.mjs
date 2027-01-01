export default function screens() {
    const list = [];
    list.push({
        name: "practice",
        path: "/practice/",
        extremes: false,
        act: (page) => page.getByRole("list", { name: "Players left" }).waitFor(),
    });
    return list;
}
