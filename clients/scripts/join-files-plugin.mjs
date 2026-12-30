// A Vite plugin for the dashboard build: joins the small files that pages share.
//
// Left alone, the build makes one file for every set of pages that share some code. With a
// hundred pages that is hundreds of files, a third of them under 800 bytes, and each new page
// cuts them smaller: the Board loaded 86. A phone pays for every file, however small (a
// request, a reply, and text that packs worse alone), so two files are joined when that costs
// less than the code a page then loads and doesn't use.

/** What one file costs a page, in bytes of source: what a phone on a slow line takes longer
 * for one more file. Tried from 500 to 5,000 on 12-30: a higher one saves few files more, and
 * the pages load ever more code they don't use. */
export const FILE_COST = 3000;

/** A page of the bottom bar counts as this many others: they are opened more. */
export const OFTEN = 2;
const BUSY =
    /\/(league\/(main|ThisWeek|Lineup|Waivers|TradeAnalyzer)|board\/main|stats\/main|account\/main|dashboard\/(main|boot-app|live-part))\.tsx?$/;

/** Every module reached from `id` by plain imports, itself too. */
function reached(id, imports) {
    const found = new Set([id]);
    for (const one of found) for (const next of imports(one)) found.add(next);
    return found;
}

const count = (bits) => {
    let n = 0;
    for (let rest = bits; rest !== 0n; rest &= rest - 1n) n += 1;
    return n;
};

/** Whether only one bit is set, and which is the highest. */
const one = (bits) => bits !== 0n && (bits & (bits - 1n)) === 0n;
const place = (bits) => bits.toString(2).length - 1;

/** What is on the page already when each entry is asked for, as well as what the entry brings:
 * a piece loaded with import() finds the code of the page that asks for it. */
function here(entries, imports, askedBy) {
    const brings = new Map(entries.map((entry) => [entry, reached(entry, imports)]));
    // Everything at first, then less, until each has only what every way to it brings.
    const all = new Set([...brings.values()].flatMap((ids) => [...ids]));
    const found = new Map(
        entries.map((entry) => [entry, askedBy(entry).length === 0 ? new Set() : all]),
    );
    for (let moved = true; moved;) {
        moved = false;
        for (const entry of entries) {
            const now = found.get(entry);
            if (now.size === 0) continue;
            const ways = entries.filter((way) =>
                askedBy(entry).some((asker) => brings.get(way).has(asker)),
            );
            const left = new Set(
                [...now].filter((id) =>
                    ways.every((way) => brings.get(way).has(id) || found.get(way).has(id)),
                ),
            );
            if (left.size === now.size) continue;
            found.set(entry, left);
            moved = true;
        }
    }
    return { brings, found };
}

/** The files before any is joined: one for each set of entries that load the same code.
 * `{ ids, size, users, has, uses, fixed }`: `users` has a bit for each entry that waits for
 * the file, `has` one for each that finds it on the page, `uses` the files it imports. An entry's own file is `fixed`: nothing is joined to it. */
function filesOf(entries, imports, size, askedBy) {
    const { brings, found } = here(entries, imports, askedBy);
    const users = new Map();
    const own = new Map(entries.map((entry) => [entry, entry]));
    entries.forEach((entry, at) => {
        for (const id of brings.get(entry)) {
            const its = users.get(id) ?? { waits: 0n, brought: 0n, has: 0n };
            its.brought |= 1n << BigInt(at);
            if (!found.get(entry).has(id)) its.waits |= 1n << BigInt(at);
            users.set(id, its);
            // Two modules that import each other stay in one file.
            if (!own.has(id) && reached(id, imports).has(entry)) own.set(id, entry);
        }
    });
    entries.forEach((entry, at) => {
        for (const id of found.get(entry)) if (users.has(id)) users.get(id).has |= 1n << BigInt(at);
    });
    const byKey = new Map();
    const fileOf = new Map();
    for (const [id, { waits, brought, has }] of users) {
        // What only one entry brings stays in that entry's file.
        const home = own.get(id) ?? (one(brought) ? entries[place(brought)] : waits);
        if (!byKey.has(home))
            byKey.set(home, {
                ids: [],
                size: 0,
                users: waits,
                has: ~0n,
                uses: new Set(),
                fixed: home !== waits,
            });
        const file = byKey.get(home);
        file.ids.push(id);
        file.size += size(id);
        file.has &= has;
        fileOf.set(id, file);
    }
    for (const [id, file] of fileOf)
        for (const next of imports(id))
            if (fileOf.get(next) !== file) file.uses.add(fileOf.get(next));
    return [...byKey.values()];
}

/** Every file that `files` import, and what those import. */
function used(files) {
    const found = new Set(files.flatMap((file) => [...file.uses]));
    for (const file of found) for (const next of file.uses) found.add(next);
    return found;
}

/** What joining two files does: who then loads code it doesn't use, `[file, entries]`. A page
 * that had only one of them loads the other too, and every file that one imports. */
function newcomers(a, b) {
    const both = a.users | b.users;
    return [...new Set([a, b, ...used([a, b])])].map((file) => [
        file,
        both & ~file.users & ~file.has,
    ]);
}

/** What joining two files saves all pages together, in bytes; below nothing when it costs. */
export function gain(a, b, busy = 0n) {
    const weight = (bits) => count(bits) + (OFTEN - 1) * count(bits & busy);
    return newcomers(a, b).reduce(
        (sum, [file, bits]) =>
            sum - (file.size + (file === a || file === b ? 0 : FILE_COST)) * weight(bits),
        FILE_COST * weight(a.users & b.users),
    );
}

/** Whether `from` imports `to` by way of another file: joined, the two would wait for that
 * file and it for them. */
const byWayOfAnother = (from, to) => used([{ uses: from.uses.difference(new Set([to])) }]).has(to);

/** How much more code than its saved files are worth a page may load, in bytes of source
 * (about 2 kB on its way to a phone). At nothing no joining could ever start. */
export const LENT = 8000;

/** What each entry has saved so far, and whether it can take one more joining: no page pays
 * for what the others save. */
function accounts(entries) {
    const saved = entries.map(() => 0);
    const after = (a, b) => {
        const news = newcomers(a, b);
        return saved.map((sum, at) => {
            const its = (bits) => ((bits >> BigInt(at)) & 1n) === 1n;
            let now = sum + (its(a.users & b.users) ? FILE_COST : 0);
            for (const [file, bits] of news)
                if (its(bits)) now -= file.size + (file === a || file === b ? 0 : FILE_COST);
            return now;
        });
    };
    return {
        /** Whether they may be joined; counted when they may. */
        take(a, b) {
            const next = after(a, b);
            if (next.some((sum, at) => sum < -LENT && sum < saved[at])) return false;
            next.forEach((sum, at) => (saved[at] = sum));
            return true;
        },
    };
}

/** Joins `b` into `a`. */
function join(a, b, files) {
    for (const [file, bits] of newcomers(a, b)) file.users |= bits;
    a.ids.push(...b.ids);
    a.size += b.size;
    a.has |= b.has;
    a.users = (a.users | b.users) & ~a.has;
    for (const file of b.uses) a.uses.add(file);
    for (const file of files) if (file.uses.delete(b)) file.uses.add(a);
    a.uses.delete(a);
}

/** The shared files after joining, each a list of module ids. `entries`: every page's script
 * and every module loaded with import(). `askedBy`: the modules that load an entry that way,
 * none for a page. `often`: which entries count for more. */
export function plan(entries, imports, size, askedBy, often = () => false) {
    const sorted = [...entries].sort();
    const files = filesOf(sorted, imports, size, askedBy);
    const busy = sorted.reduce(
        (bits, id, at) => (often(id) ? bits | (1n << BigInt(at)) : bits),
        0n,
    );
    const open = files.filter((file) => !file.fixed);
    const kept = accounts(sorted);
    for (;;) {
        // The best pair first. Pairs that would wait for each other are passed over.
        const pairs = [];
        for (let i = 0; i < open.length; i += 1)
            for (let j = i + 1; j < open.length; j += 1) {
                const saved = gain(open[i], open[j], busy);
                if (saved > 0) pairs.push([saved, open[i], open[j]]);
            }
        pairs.sort((x, y) => y[0] - x[0]);
        const touched = new Set();
        for (const [, a, b] of pairs) {
            if (touched.has(a) || touched.has(b)) continue;
            if (byWayOfAnother(a, b) || byWayOfAnother(b, a)) continue;
            // What was joined since the pairs were weighed can have made this one dear.
            if (gain(a, b, busy) <= 0 || !kept.take(a, b)) continue;
            join(a, b, files);
            files.splice(files.indexOf(b), 1);
            open.splice(open.indexOf(b), 1);
            touched.add(a).add(b);
        }
        if (touched.size === 0) return open.map((file) => file.ids);
    }
}

/** Code without its comments and spacing, which the build takes out. */
const bare = (code) => code.replace(/\/\*[\s\S]*?\*\/|^\s*\/\/.*$/gm, "").replace(/\s+/g, " ");

/** The file's name in the build: its longest module's, so a list of files can be read. Marked,
 * because the pages' own files are looked up by name (early-start-plugin.mjs). */
function nameOf(ids, size) {
    const longest = ids.reduce((best, id) => (size(id) > size(best) ? id : best));
    return `shared-${longest.replace(/^.*\/|\.\w+(\?.*)?$/g, "")}`;
}

/** `ONTHECLOCK_JOIN_FILES=off` leaves the files as they are: what a page's own code weighs
 * (scripts/page-weight.mjs) must not move because another page's files were joined. */
export function joinFilesPlugin(on = process.env.ONTHECLOCK_JOIN_FILES !== "off") {
    const names = new Map();
    return {
        name: "ontheclock-join-files",
        outputOptions: (options) => {
            if (!on) return null;
            // Each module goes where the plan has it, not where a neighbor went.
            const codeSplitting = {
                includeDependenciesRecursively: false,
                groups: [{ name: (id) => names.get(id) ?? null }],
            };
            return { ...options, codeSplitting };
        },
        buildEnd(error) {
            names.clear();
            if (!on || error) return;
            const infos = new Map(
                [...this.getModuleIds()].map((id) => [id, this.getModuleInfo(id)]),
            );
            const imports = (id) =>
                infos.get(id)?.importedIds.filter((next) => infos.has(next)) ?? [];
            const size = (id) => bare(infos.get(id)?.code ?? "").length;
            const entries = [...infos.values()]
                .filter((one) => one.isEntry || one.dynamicImporters.length > 0)
                .map((one) => one.id);
            const page = (id) => infos.get(id).isEntry;
            const askedBy = (id) => (page(id) ? [] : infos.get(id).dynamicImporters);
            const taken = new Set();
            for (const ids of plan(entries, imports, size, askedBy, (id) => BUSY.test(id))) {
                let name = nameOf(ids, size);
                while (taken.has(name)) name += "-2";
                taken.add(name);
                for (const id of ids) names.set(id, name);
            }
        },
    };
}
