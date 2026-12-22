/** Saying which of a league's scoring rules the projected points leave out. */

const GROUPS: readonly (readonly [RegExp, string])[] = [
  [/^(pts_allow|yds_allow|espn_stat_(121|125)$)/, "defense points and yards allowed"],
  [/^((def_)?(st_|kr_|pr_)?td|fum_rec_td|def_2pt)$/, "return, fumble and defense scores"],
  [/^(def_)?(kr|pr)_yd$/, "return yards"],
  [/^bonus_/, "big-game bonuses"],
  [/_td_(40|50)p$/, "long touchdown bonuses"],
  [/^(fgm|fgmiss)(_0_19|_20_29|_30_39)?$/, "short or unsorted field goals"],
  [/^pass_sack$/, "sacks taken"],
  [/^rec_tgt$/, "targets"],
];

/** ESPN's 1-point safety: once in several seasons, so not worth a line. */
const NEGLIGIBLE = new Set(["espn_stat_209"]);

/** One sentence naming the rules in `rulesNotApplied` that pay something, or null. */
export function unappliedNote(
  rules: Readonly<Partial<Record<string, number>>> | null | undefined,
): string | null {
  const named = new Set<string>();
  let others = 0;
  for (const [key, points] of Object.entries(rules ?? {})) {
    if (points === undefined || points === 0 || NEGLIGIBLE.has(key)) continue;
    const group = GROUPS.find(([pattern]) => pattern.test(key));
    if (group === undefined) others += 1;
    else named.add(group[1]);
  }
  const parts = GROUPS.map(([, name]) => name).filter((name) => named.has(name));
  if (others > 0) {
    const rest = parts.length > 0 ? "other " : "";
    parts.push(`${others} ${rest}league ${others === 1 ? "rule" : "rules"}`);
  }
  return parts.length === 0 ? null : `Not in the projected points: ${parts.join(", ")}.`;
}
