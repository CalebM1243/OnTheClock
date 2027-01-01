// What every-screen.e2e.mjs and more-screens.e2e.mjs ask of an open page. Each function runs
// inside the page, so it can use nothing from this file.
/** 1: in each group of choices, the chosen one's backgrounds and borders are its own. */
export function chosenProblems() {
    const CHOSEN = [
        '[aria-pressed="true"]',
        '[aria-selected="true"]',
        '[aria-checked="true"]',
        '[aria-current]:not([aria-current="false"])',
        "input[type=radio]:checked",
    ];
    const shown = (e) => e.getBoundingClientRect().width > 0 && e.checkVisibility();
    const clear = (color) => color === "transparent" || /^rgba\(.*, 0\)$/.test(color);
    // What is seen behind an element: a see-through box shows what is under it.
    const under = (e) => {
        for (let at = e; at !== null; at = at.parentElement) {
            const color = globalThis.getComputedStyle(at).backgroundColor;
            if (!clear(color)) return color;
        }
        return "page";
    };
    const paint = (e, part) => {
        const s = globalThis.getComputedStyle(e, part);
        if (part !== null && (s.content === "none" || s.display === "none")) return "";
        const bg = clear(s.backgroundColor) ? under(e) : s.backgroundColor;
        const edges = ["Top", "Right", "Bottom", "Left"].map((side) => {
            const color = s[`border${side}Color`];
            const none = s[`border${side}Style`] === "none" || s[`border${side}Width`] === "0px";
            return none || clear(color) || color === bg
                ? "-"
                : `${s[`border${side}Width`]} ${color}`;
        });
        const line = s.outlineStyle === "none" ? "-" : `${s.outlineWidth} ${s.outlineColor}`;
        return `${bg} ${edges.join(" ")} ${line}`;
    };
    const look = (e) =>
        [e, ...e.querySelectorAll("*:not(img):not(svg *)")]
            .flatMap((part) => [paint(part, null), paint(part, "::before"), paint(part, "::after")])
            .join("|");
    // A radio is seen by its own dot, unless it is hidden and its label stands for it.
    const face = (e) => (e.matches("input[type=radio]") ? (e.closest("label") ?? e) : e);
    const dot = (e) => {
        if (!e.matches("input[type=radio]")) return false;
        const s = globalThis.getComputedStyle(e);
        const box = e.getBoundingClientRect();
        return s.appearance !== "none" && s.opacity !== "0" && box.width > 8;
    };
    /** The others of the group: the nearest box around it that holds one not chosen. */
    const others = (e, selector) => {
        const radio = e.matches("input[type=radio]");
        const attribute = /\[(aria-\w+)/.exec(selector)?.[1];
        const same = radio
            ? `input[type=radio][name="${e.name}"]:not(:checked)`
            : attribute === "aria-current"
              ? `${e.tagName}:not([aria-current]), ${e.tagName}[aria-current="false"]`
              : `[${attribute}="false"]`;
        for (let box = e.parentElement, up = 0; box !== null && up < 4; up += 1) {
            const found = [...box.querySelectorAll(same)].filter((one) => shown(face(one)));
            if (found.length > 0) return found;
            box = box.parentElement;
        }
        return [];
    };
    return CHOSEN.flatMap((selector) =>
        [...document.querySelectorAll(selector)]
            .filter((e) => shown(face(e)) && !dot(e))
            .flatMap((e) => {
                const mine = look(face(e));
                const twin = others(e, selector).find((other) => look(face(other)) === mine);
                const words = (one) => face(one).textContent.trim().slice(0, 30);
                return twin === undefined
                    ? []
                    : [`chosen: "${words(e)}" looks like "${words(twin)}" (${selector})`];
            }),
    );
}

/** 2: a bar or meter (no words in it) has a fill or an edge that isn't the page's. */
export function barProblems() {
    const clear = (color) => color === "transparent" || /^rgba\(.*, 0\)$/.test(color);
    const page = globalThis.getComputedStyle(document.body).backgroundColor;
    const seen = (e) => {
        if (e.getBoundingClientRect().width === 0) return false;
        const s = globalThis.getComputedStyle(e);
        if (!clear(s.backgroundColor) && s.backgroundColor !== page) return true;
        return ["Top", "Right", "Bottom", "Left"].some(
            (side) =>
                s[`border${side}Style`] !== "none" &&
                s[`border${side}Width`] !== "0px" &&
                !clear(s[`border${side}Color`]) &&
                s[`border${side}Color`] !== page,
        );
    };
    return [...document.querySelectorAll("body [class]")]
        .filter((e) => [...e.classList].some((name) => /(bar|meter|track)$/.test(name)))
        .filter((e) => {
            const box = e.getBoundingClientRect();
            return box.width > 8 && box.height > 0 && box.height <= 40 && e.checkVisibility();
        })
        .filter((e) => e.textContent.trim() === "")
        .filter((e) => ![e, ...e.querySelectorAll("*")].some(seen))
        .map((e) => `bar: .${[...e.classList].join(".")} can't be seen`);
}

/** 3: one h1, and no level skipped on the way down. */
export function titleProblems() {
    const levels = [...document.querySelectorAll("h1, h2, h3, h4, h5, h6, [role=heading]")]
        .filter((h) => h.checkVisibility())
        .map((h) => ({
            level: Number(h.getAttribute("aria-level") ?? h.tagName.slice(1)),
            words: h.textContent.trim().slice(0, 30),
        }));
    const first = levels.filter(({ level }) => level === 1).length;
    const skipped = levels.filter(({ level }, i) => i > 0 && level > levels[i - 1].level + 1);
    return [
        ...(first === 1 ? [] : [`titles: ${first} h1 on the page`]),
        ...skipped.map((h) => `titles: "${h.words}" is an h${h.level} that skips a level`),
    ];
}

/** 4: no two visible boxes or menus go by the same name. */
export function nameProblems() {
    const text = (node) => {
        const copy = node.cloneNode(true);
        for (const inner of copy.querySelectorAll("select, textarea, input")) inner.remove();
        return copy.textContent.trim();
    };
    const name = (box) => {
        const by = box.getAttribute("aria-labelledby");
        if (by !== null)
            return by
                .split(/\s+/)
                .map((id) => document.getElementById(id)?.textContent.trim() ?? "")
                .join(" ");
        return (
            box.getAttribute("aria-label") ??
            (box.labels?.length > 0 ? text(box.labels[0]) : null) ??
            box.getAttribute("placeholder") ??
            box.getAttribute("title") ??
            ""
        );
    };
    const names = [
        ...document.querySelectorAll(
            "select, textarea, input:not([type=hidden], [type=radio], [type=checkbox], [type=button], [type=submit])",
        ),
    ]
        .filter((box) => box.getBoundingClientRect().width > 0 && box.checkVisibility())
        .map(name);
    const twice = names.filter((one, i) => one !== "" && names.indexOf(one) !== i);
    return [...new Set(twice)].map((one) => `names: two fields are called "${one}"`);
}
