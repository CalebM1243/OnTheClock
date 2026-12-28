// A Vite plugin for the dashboard build: what a search result, a link preview and a visitor
// without scripts get to see of the public pages (backend api/search.py lists them).
//
// * Each public page gets a description and link preview tags. The server adds the full
//   web address when it serves the page, so the address never stands in this repository.
// * The front page gets its own words in a <noscript>: some search engines and most
//   assistants never run scripts, and without it they find an empty page. The words are
//   taken from the front page's own code, so the two can't drift apart.
import { resolve } from "node:path";

import { runnerImport } from "vite";

/** One sentence or two for each page but the front page, which has its own in its index.html.
 * A link to any page gets sent to a friend, so each one says what it is, and never anything
 * about a person or their league. Under 160 characters: the rest is cut off. */
export const DESCRIPTIONS = {
    "/guide/index.html":
        "How to use Handcuff in a Sleeper or ESPN league: set it up, read the live draft advice, then your lineup, waivers and trades all season.",
    "/privacy/index.html":
        "What Handcuff keeps about you and your fantasy football leagues, how long, and how to have it removed.",
    "/terms/index.html": "The terms of use of Handcuff, a free fantasy football helper.",
    "/new/index.html":
        "What changed lately in Handcuff, the free fantasy football helper, in plain words.",
    "/stats/index.html":
        "How Handcuff's fantasy football advice did in replays of real Sleeper drafts, with the range for every number and how we tested it.",
    "/guillotine/index.html":
        "Free guillotine league survival calculator: type a few projections and see your chance of scoring lowest this week. Also Chopped and Knockout.",
    "/strategies/index.html":
        "Zero RB, Hero RB, late quarterback, handcuffs and more: fantasy football draft strategies tested on real Sleeper drafts and real results.",
    "/handcuffs/index.html":
        "Should you handcuff your running back? Tested on real drafts, with every NFL team's starter and backup, refreshed daily.",
    "/sunday/index.html":
        "Every matchup of your fantasy football league, live on a TV: scores, players still to play and who is likelier to win.",
    "/streamers/index.html":
        "Every fantasy football defense and kicker for the next four weeks in one grid, with who is free in your league.",
    "/trending/index.html":
        "The fantasy football players everybody is adding and dropping today, and whether they are free in your leagues.",
    "/league/index.html":
        "Your fantasy football week in one place: lineup, waivers, trades and matchup, for Sleeper and ESPN leagues.",
    "/board/index.html":
        "Rank players into your own fantasy football tiers for your league's scoring, ready for draft night.",
    "/rookies/index.html":
        "This year's NFL rookies for fantasy football: depth chart place, our rank and average draft pick.",
    "/practice/index.html":
        "Practice your fantasy football draft against computer managers, with your league's settings.",
    "/trade-check/index.html":
        "Check a fantasy football trade: name the players on both sides and see who gets more. No league needed.",
    "/moves/index.html": "NFL players Sleeper lists at a new club, with what each left behind.",
    "/touchdowns/index.html":
        "Which players have scored more or fewer touchdowns than their chances were worth.",
    "/start/index.html":
        "Who should you start? This week's expected points for any two to four players, in your scoring.",
    "/keepers/index.html":
        "Which players to keep in your fantasy football league, and what each one costs you in the draft.",
    "/picks/index.html": "Pick the winner of every NFL game each week and see your record.",
    "/scouting/index.html":
        "See how each manager in your fantasy football league has drafted in past seasons.",
    "/teams/index.html":
        "Every NFL team's depth chart, who is hurt, who is next up and the games ahead.",
    "/scoring/index.html":
        "See which players your fantasy football league's scoring makes worth more, and which less.",
    "/cheatsheet/index.html":
        "A fantasy football draft cheat sheet for your league's scoring, ready to print.",
    "/leaders/index.html":
        "The best fantasy football team of the week, and the top scorers at each position.",
    "/corrections/index.html":
        "See which fantasy football scores changed after the week was over, and whether yours did.",
    "/career/index.html":
        "Every fantasy football season you have played on Sleeper, on one page: titles, record and favorites.",
    "/rewind/index.html":
        "Replay your past fantasy football draft and see how it would have gone with Handcuff's advice.",
    "/season/index.html": "Your fantasy football season as a few cards, to swipe through and send.",
    "/outlook/index.html":
        "This week's NFL game weather and each club's expected points, on one page.",
    "/how-long-out/index.html":
        "How many weeks fantasy football players missed with a hamstring, knee, ankle and other injuries.",
    "/rankings/index.html":
        "Fantasy football rankings for this week and the rest of the season, in your scoring.",
    "/dynasty/index.html":
        "Dynasty fantasy football player values, to check a trade before you offer it.",
    "/host/index.html":
        "Host a fantasy football draft at home: type the picks in and show the draft board on your TV.",
    "/extension/index.html":
        "Get the Handcuff Chrome extension: live draft advice beside your Sleeper or ESPN draft.",
    "/account/index.html": "Your Handcuff account: what is kept about you, and how to delete it.",
    "/hindsight/index.html":
        "The best team you could have drafted from your spot, if you had known.",
    "/recap/index.html": "A week of a fantasy football league, told in plain words.",
    "/try/index.html":
        "A short fantasy football mock draft, no sign-up: make four picks in a 12-team draft and see how they turn out. About a minute.",
    "/roles/index.html":
        "Which running backs, receivers and tight ends are playing more or less: snaps, targets and carries over the last two games.",
    "/problem/index.html": "Tell us what went wrong in Handcuff, a free fantasy football helper.",
};

const FRONT = "/index.html";
const PICTURE = [
    '<meta property="og:image" content="/app/share.png" />',
    '<meta property="og:image:width" content="1200" />',
    '<meta property="og:image:height" content="630" />',
    '<meta property="og:image:alt" content="Handcuff: built to help you win your league, beside the draft panel." />',
    '<meta name="twitter:card" content="summary_large_image" />',
];

const escaped = (text) =>
    text
        .replaceAll("&", "&amp;")
        .replaceAll("<", "&lt;")
        .replaceAll(">", "&gt;")
        .replaceAll('"', "&quot;");

/** The page with its description and preview tags after its title. */
export function withDescription(html, path) {
    const text = DESCRIPTIONS[path];
    if (text === undefined) return html;
    return html.replace(/<title>([^<]*)<\/title>/, (title, name) =>
        [
            title,
            `<meta name="description" content="${escaped(text)}" />`,
            '<meta property="og:type" content="website" />',
            '<meta property="og:site_name" content="Handcuff" />',
            `<meta property="og:title" content="${name.trim().replaceAll('"', "&quot;")}" />`,
            `<meta property="og:description" content="${escaped(text)}" />`,
            ...PICTURE,
        ].join("\n"),
    );
}

/** The front page in plain HTML, from the words its code shows. */
export function plainFront({ HEADLINE, LEDE, WORKS_WITH, LIMITS, RESULT, COVERS }) {
    const { championships, playoffs, qualifier, how } = RESULT;
    const covers = COVERS.map(({ title, text, number }) => {
        const extra = number === undefined ? "" : ` ${escaped(`${number.line} ${number.note}`)}`;
        return `<li><strong>${escaped(title)}.</strong> ${escaped(text)}${extra}</li>`;
    });
    return [
        "<noscript>",
        "<style>.otc-boot{display:none}.otc-plain{max-width:640px;margin:0 auto;padding:24px;font:16px/1.5 system-ui,sans-serif;color:CanvasText;background:Canvas}</style>",
        '<div class="otc-plain">',
        "<p>Handcuff</p>",
        `<h1>${escaped(HEADLINE)}</h1>`,
        `<p>${escaped(LEDE)} ${escaped(WORKS_WITH)}.</p>`,
        "<p>Handcuff needs JavaScript, which is off in this browser. Turn it on, then reload.</p>",
        `<p><strong>${escaped(`${championships.value} ${championships.label}`)}.</strong> ${escaped(championships.rates)}. ` +
            `${escaped(playoffs.title)}: ${escaped(`${playoffs.ours.value} ${playoffs.ours.label}, ${playoffs.without.value} ${playoffs.without.label}`)}. ` +
            `${escaped(qualifier)} <a href="${escaped(how.href)}">${escaped(how.label)}</a></p>`,
        "<ul>",
        ...covers,
        "</ul>",
        `<p>${escaped(LIMITS)}</p>`,
        '<p><a href="guide/">Guide</a> <a href="privacy/">Privacy</a> <a href="terms/">Terms</a></p>',
        "</div>",
        "</noscript>",
    ].join("\n");
}

export async function frontWords() {
    const file = resolve(import.meta.dirname, "../src/dashboard/front/FrontPage.tsx");
    const { module } = await runnerImport(file, { configFile: false, logLevel: "error" });
    return module;
}

export function searchHeadPlugin() {
    return {
        name: "ontheclock-search-head",
        transformIndexHtml: {
            order: "post",
            handler: async (html, context) => {
                if (context.path !== FRONT) return withDescription(html, context.path);
                return html.replace("</body>", `${plainFront(await frontWords())}\n</body>`);
            },
        },
    };
}
