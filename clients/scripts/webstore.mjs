// What the Chrome Web Store build of the extension changes in the manifest, and the
// rules a build must meet before it is uploaded. The rules are the store's own (a
// manifest it refuses) plus ours (the fewest permissions the extension needs, each
// one justified in docs/STORE_LISTING.md), so a change that widens what the extension
// may do fails a test instead of surprising a store reviewer, or a user.

import { ICON_SIZES } from "./icons.mjs";

/** Permissions the extension may ask for at install, and why (the listing's
 * justifications; docs/STORE_LISTING.md says the same). */
export const PERMISSIONS = {
    storage: "keeps the settings, the sign-in and the panel's layout on this computer",
    identity: "Sign in with Google (chrome.identity.launchWebAuthFlow)",
    activeTab: "the toolbar button shows help for the page it is clicked on",
    alarms: "wakes the extension every few minutes to refresh ESPN leagues the user has opened",
};

/** Permissions asked for later, from a switch on the settings page, never at install. */
export const OPTIONAL_PERMISSIONS = {
    background:
        "lets Chrome start with the computer and keep running with no window, so ESPN leagues stay current when Chrome is closed; asked only when the user turns that switch on",
};

/** The only sites whose pages the extension runs on. */
export const PAGE_HOSTS = ["sleeper.com", "sleeper.app", "fantasy.espn.com"];

/** Handcuff's own server, the one host it may reach from install on. */
export const SERVER_HOST = "ontheclock-production.up.railway.app";

/** ESPN's data host. With a host permission for it, the worker's own requests carry the
 * person's ESPN login, so a league they opened stays current with no tab open. */
export const ESPN_API_HOST = "lm-api-reads.fantasy.espn.com";

/** Where ESPN takes a lineup change the person tapped and confirmed (issue #2010). */
export const ESPN_WRITE_HOST = "lm-api-writes.fantasy.espn.com";

/** The only web pages that may message the extension: our own app's (the Lineup page asks for
 * a change by its number; src/extension/lineup-site.ts checks again who asks). */
export const SITE_PAGES = [`https://${SERVER_HOST}/app/*`];

/** The hosts the Web Store build may reach from install on. */
export const INSTALL_HOSTS = [SERVER_HOST];

/** Addresses only a developer's own server uses: not in the store build at all. */
const LOCAL_HOSTS = ["http://localhost/*", "http://127.0.0.1/*"];

/** The two hosts the store build may ask for later, each from its own box on the settings
 * page: ESPN's data host (keeps opened leagues current) and the one that takes a lineup
 * change. It has no permission for a server of one's own. */
export const LATER_HOSTS = [`https://${ESPN_API_HOST}/*`, `https://${ESPN_WRITE_HOST}/*`];

export const MAX_NAME = 75;
export const MAX_SHORT_NAME = 12;
export const MAX_DESCRIPTION = 132;

/** The store shows the manifest's name as the listing's title. Another fantasy football
 * site is called Handcuff, so the title always says what this one is. */
export const STORE_TITLE = "Handcuff: Fantasy Football Helper";

/** The manifest as the store takes it. Doesn't change `manifest`. */
export function forWebStore(manifest) {
    const out = JSON.parse(JSON.stringify(manifest));
    delete out.key;
    out.short_name = out.name;
    out.name = STORE_TITLE;
    out.host_permissions = (out.host_permissions ?? []).filter(
        (host) => !LATER_HOSTS.includes(host) && !LOCAL_HOSTS.includes(host),
    );
    out.optional_host_permissions = [...LATER_HOSTS];
    out.externally_connectable = {
        matches: (out.externally_connectable?.matches ?? []).filter((m) => SITE_PAGES.includes(m)),
    };
    return out;
}

/** Chrome's version rule: one to four dot-separated whole numbers, each 0-65535 with no
 * leading zero, not all zero. */
export function validVersion(version) {
    if (typeof version !== "string") return false;
    const parts = version.split(".");
    if (parts.length < 1 || parts.length > 4) return false;
    if (!parts.every((part) => /^(0|[1-9]\d{0,4})$/.test(part) && Number(part) <= 65535))
        return false;
    return parts.some((part) => part !== "0");
}

/** Whether `later` is a higher version than `earlier` (as Chrome compares them). */
export function versionAfter(later, earlier) {
    const a = later.split(".").map(Number);
    const b = earlier.split(".").map(Number);
    for (let i = 0; i < 4; i += 1) {
        const difference = (a[i] ?? 0) - (b[i] ?? 0);
        if (difference !== 0) return difference > 0;
    }
    return false;
}

function hostOf(pattern) {
    const match = /^(\*|https?):\/\/([^/]+)\/.*$/.exec(pattern);
    return match === null ? null : { scheme: match[1], host: match[2] };
}

/**
 * What is wrong with a Chrome Web Store build: `manifest` and `files` (the build's file
 * names, "/"-separated, and for icons their pixel sizes: `{ name: size }`), as lines.
 * Empty when it may be uploaded.
 */
export function storeProblems(manifest, files, iconSizes = {}) {
    const problems = [];
    const has = (name) => files.includes(name);
    if (manifest.manifest_version !== 3) problems.push("manifest_version must be 3");
    for (const field of ["key", "update_url"])
        if (field in manifest) problems.push(`"${field}" must not be in a store build`);
    if (typeof manifest.name !== "string" || manifest.name.length === 0) problems.push("no name");
    else if (manifest.name.length > MAX_NAME) problems.push(`name is over ${MAX_NAME} characters`);
    if (manifest.short_name !== undefined && manifest.short_name.length > MAX_SHORT_NAME)
        problems.push(`short_name is over ${MAX_SHORT_NAME} characters`);
    if (typeof manifest.description !== "string" || manifest.description.length === 0)
        problems.push("no description");
    else if (manifest.description.length > MAX_DESCRIPTION)
        problems.push(
            `description is ${manifest.description.length} characters; the store allows ${MAX_DESCRIPTION}`,
        );
    if (!validVersion(manifest.version)) problems.push(`version ${manifest.version} is not valid`);

    for (const size of ICON_SIZES) {
        const icon = manifest.icons?.[String(size)];
        if (typeof icon !== "string" || !has(icon)) problems.push(`no ${size} px icon`);
        else if (iconSizes[icon] !== undefined && iconSizes[icon] !== size)
            problems.push(`${icon} is ${iconSizes[icon]} px, not ${size}`);
    }
    const toolbar = manifest.action?.default_icon;
    if (
        typeof toolbar !== "object" ||
        toolbar === null ||
        Object.keys(toolbar).length === 0 ||
        !Object.values(toolbar).every(has)
    )
        problems.push("the toolbar button has no icon");

    for (const permission of manifest.permissions ?? [])
        if (!(permission in PERMISSIONS))
            problems.push(`permission "${permission}" is not one the store build may ask for`);
    for (const permission of manifest.optional_permissions ?? [])
        if (!(permission in OPTIONAL_PERMISSIONS))
            problems.push(
                `optional permission "${permission}" is not one the store build may ask for`,
            );
    for (const host of manifest.host_permissions ?? []) {
        const parsed = hostOf(host);
        if (parsed === null || parsed.scheme !== "https" || !INSTALL_HOSTS.includes(parsed.host))
            problems.push(
                `host permission ${host} at install: only ${INSTALL_HOSTS.join(", ")} may be`,
            );
    }
    for (const host of manifest.optional_host_permissions ?? [])
        if (!LATER_HOSTS.includes(host))
            problems.push(
                `optional host permission ${host}: the store build may only ask for ${LATER_HOSTS.join(", ")}`,
            );
    if (JSON.stringify(manifest).includes("<all_urls>"))
        problems.push("<all_urls> is never needed");

    for (const script of manifest.content_scripts ?? []) {
        for (const match of script.matches ?? []) {
            const parsed = hostOf(match);
            if (parsed === null || parsed.scheme !== "https" || !PAGE_HOSTS.includes(parsed.host))
                problems.push(`content script on ${match}: only ${PAGE_HOSTS.join(", ")}`);
        }
        for (const file of script.js ?? [])
            if (!has(file)) problems.push(`content script ${file} is not in the build`);
    }
    if (!has(manifest.background?.service_worker ?? ""))
        problems.push("the service worker is not in the build");
    if (manifest.content_security_policy !== undefined)
        problems.push("keep Chrome's default content security policy (no remote or eval'd code)");
    const { matches: pages = [], ...others } = manifest.externally_connectable ?? {};
    if (Object.keys(others).length > 0 || pages.some((page) => !SITE_PAGES.includes(page)))
        problems.push("no web page but our own app's may message the extension");
    if (files.some((name) => name === "dev-build.txt"))
        problems.push("a development build was packaged");
    return problems;
}

/** Remotely hosted or eval'd code in a built script: the store refuses both. */
export function codeProblems(name, text) {
    const problems = [];
    if (/\beval\s*\(/.test(text)) problems.push(`${name} calls eval`);
    if (/\bnew\s+Function\s*\(/.test(text)) problems.push(`${name} builds a Function from text`);
    if (/\bimportScripts\s*\(/.test(text)) problems.push(`${name} imports scripts at run time`);
    if (/<script[^>]+src=["']https?:/i.test(text)) problems.push(`${name} loads a remote script`);
    return problems;
}
