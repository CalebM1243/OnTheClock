import { check } from "../audit.mjs";
import { openTab } from "../league-page-tools.mjs";

export default function screens() {
    const list = [];
    // A league that hasn't drafted (#954, #1424): the first tab is its draft, the others say
    // when they open and lead there in one tap.
    for (const [id, label, opens] of [
        ["lineup", "Lineup", "Your lineup opens after your draft"],
        ["waivers", "Waivers", "Waivers open after your draft"],
        ["trade", "Trades", "Trades open after your draft"],
    ])
        for (const [kind, status, title] of [
            ["pre", "pre_draft", opens],
            ["on", "drafting", opens],
            ["over", "complete", "This season is over"],
        ])
            list.push({
                name: `league-${id}-${kind}-draft`,
                path: "/league/",
                extremes: false,
                state: {
                    guillotine: false,
                    name: "Office",
                    status,
                    draftId: "9001",
                    hasPlayers: false,
                },
                act: async (page) => {
                    await openTab(page, label);
                    await page.getByRole("heading", { name: title }).waitFor();
                    if (status !== "complete") {
                        await page.getByRole("button", { name: "Go to your draft" }).click();
                        const link = page.getByRole("link", {
                            name:
                                status === "drafting"
                                    ? "Go to your draft"
                                    : "Follow this league's draft",
                        });
                        check(
                            (await link.getAttribute("href")) === "/app/?draft=9001",
                            "follow link",
                        );
                        await openTab(page, label);
                        await page.getByRole("heading", { name: title }).waitFor();
                    }
                    check((await page.getByRole("alert").count()) === 0, `${id} ${kind}: no alert`);
                    check(
                        (await page.getByRole("button", { name: "Try again" }).count()) === 0,
                        `${id} ${kind}: no Try again`,
                    );
                },
            });
    return list;
}
