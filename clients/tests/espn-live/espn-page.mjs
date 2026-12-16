// ESPN's own pages, as the nightly test reads and presses them: the mock draft lobby,
// a room's waiting room, and the draft room. Every selector the test depends on is
// here, so when ESPN changes its page this is the one file to fix (the test then
// fails with a "Room:" line saying what it could not find).
//
// Learned from ESPN's live pages in December 2026 (docs/ESPN_MOCK_TEST.md):
// - lobby: one <tr> per room: name, draft type (Snake / Salary Cap), league type,
//   draft time, members ("0/8"); its link goes to /football/waitingroom?leagueId=N
//   (to /football/welcome when signed out);
// - waiting room: a "Join This League" button; about a minute before the draft an
//   "Enter The Draft" link to /football/draft?leagueId&seasonId&teamId&memberId;
// - draft room: the "Board" tab's grid (.draft-board-grid-pick-cell, one column per
//   team in draft order, a column's cells by round; a made pick has .completedPick,
//   .roundPick "R.P", .playerFirstName, .playerLastName, .positionPill), the
//   on-the-clock box (.current-pick-module-container, "On the Clock: Pick N", with
//   .own-pick on ours), the "DRAFT" button for ESPN's suggested pick (.pickArea
//   button.Button--draft), "Disable Autopick" after a missed turn, and the roster
//   box's team list (.roster__dropdown select: our team is chosen).

/** Everything the test needs from the draft room, read in the page. */
export function readRoom(page) {
    return page.evaluate(() => {
        const text = (element, selector) =>
            element.querySelector(selector)?.textContent.replace(/\s+/g, " ").trim() ?? "";
        const headers = [...document.querySelectorAll(".draft-board-grid-header-cell")].map(
            (cell) => cell.textContent.replace(/\s+/g, " ").trim(),
        );
        const cells = [...document.querySelectorAll(".draft-board-grid-pick-cell")];
        const teams = headers.length;
        const rounds = teams === 0 ? 0 : Math.round(cells.length / teams);
        const picks = [];
        cells.forEach((cell, index) => {
            if (!cell.classList.contains("completedPick")) return;
            const at = /^(\d+)\.(\d+)$/.exec(text(cell, ".roundPick"));
            const name =
                `${text(cell, ".playerFirstName")} ${text(cell, ".playerLastName")}`.trim();
            // Both parts of the name must be where ESPN puts them: a pick whose layout
            // moved is unreadable, not a pick of some other player.
            const whole =
                cell.querySelector(".playerFirstName") !== null &&
                cell.querySelector(".playerLastName") !== null;
            if (at === null || !whole || name === "" || teams === 0) {
                picks.push({ pickNo: -1, name, position: null, column: -1 });
                return;
            }
            const pickNo = (Number(at[1]) - 1) * teams + Number(at[2]);
            picks.push({
                pickNo,
                name,
                position: text(cell, ".positionPill") || null,
                column: rounds === 0 ? -1 : Math.floor(index / rounds),
            });
        });
        const clockBox = document.querySelector(".current-pick-module-container");
        const clockNo = /Pick\s+(\d+)/i.exec(clockBox?.textContent ?? "");
        const select = document.querySelector(".roster__dropdown select");
        const ourTeam = select?.selectedOptions?.[0]?.textContent.trim() ?? null;
        return {
            teams,
            rounds,
            cells: cells.length,
            headers,
            picks,
            onClock:
                clockNo === null
                    ? null
                    : {
                          pickNo: Number(clockNo[1]),
                          mine: clockBox.querySelector(".own-pick") !== null,
                      },
            autopick: [...document.querySelectorAll("button")].some((b) =>
                /disable autopick/i.test(b.textContent),
            ),
            ourTeam,
            ourColumn: ourTeam === null ? -1 : headers.indexOf(ourTeam),
            clock:
                document
                    .querySelector(".clock__container")
                    ?.textContent.replace(/\s+/g, " ")
                    .trim() ?? "",
        };
    });
}

/** Press ESPN's own "DRAFT" for its suggested player. True if it was there. */
export function draftSuggested(page) {
    return page.evaluate(() => {
        const button = document.querySelector(".pickArea button.Button--draft");
        button?.click();
        return button !== null && button !== undefined;
    });
}

/** Turn ESPN's autopick off again (it turns on after a missed turn). */
export function disableAutopick(page) {
    return page.evaluate(() => {
        const button = [...document.querySelectorAll("button")].find((b) =>
            /disable autopick/i.test(b.textContent),
        );
        button?.click();
        return button !== undefined;
    });
}

/** The lobby's rooms. */
export function readLobby(page) {
    return page.evaluate(() =>
        [...document.querySelectorAll("tr")]
            .map((row) => {
                const cells = [...row.querySelectorAll("td")]
                    .map((cell) => cell.textContent.replace(/\s+/g, " ").trim())
                    .filter((cell) => cell !== "");
                const link = row.querySelector("a[href]")?.getAttribute("href") ?? "";
                return { cells, link };
            })
            .filter((row) => row.cells.length >= 5 && row.link !== "")
            .map(({ cells, link }) => ({
                name: cells[0],
                draftType: cells[1],
                leagueType: cells[2],
                time: cells[3],
                members: cells[4],
                link,
            })),
    );
}

/** Join the room whose waiting room is open: true once ESPN says we joined. */
export async function joinRoom(page) {
    const joined = () =>
        page.evaluate(() =>
            /You have joined this mock draft|Leave This Mock Draft/i.test(document.body.innerText),
        );
    if (await joined()) return true;
    const clicked = await page.evaluate(() => {
        const button = [...document.querySelectorAll("button, a")].find(
            (b) => b.textContent.trim() === "Join This League",
        );
        button?.click();
        return button !== undefined;
    });
    if (!clicked) return false;
    for (let i = 0; i < 30; i += 1) {
        if (await joined()) return true;
        await page.waitForTimeout(500);
    }
    return false;
}

/** The waiting room's "Enter The Draft" address, or null while there is none. */
export function enterLink(page) {
    return page.evaluate(() => {
        const link = [...document.querySelectorAll("a[href]")].find((a) =>
            /\/football\/draft\?/.test(a.getAttribute("href") ?? ""),
        );
        return link === undefined ? null : link.href;
    });
}
