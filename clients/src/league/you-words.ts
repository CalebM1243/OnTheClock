/**
 * The built-in recap's sentences, saying "you" where they name your own team (#2579).
 * The server fills fixed sentences with names (story/builtin.py). A sentence where "you"
 * would break the grammar keeps the name. The text for the group chat is never touched.
 */
import type { WeekStory } from "../core/api.gen";

/** The server cuts a longer name in a page's sentence (builtin.py, PAGE_NAME_LIMIT). */
const NAME_LIMIT = 28;
/** "them", "their" and "it lost" may point at your team, which "you" leaves hanging. */
const POINTS_BACK = /\b(them|their)\b|\bit (still )?lost\b/i;
/** A verb that goes with a name and not with "you". */
const NOT_FOR_YOU = /^ (gets|has|is|was|does|sits|wins)\b|^ [\d.]+ back\b/;
/** "took down you" and "regrets at you" are not said. */
const NOT_AFTER = /\b(took down|regrets at) $/i;

const formsOf = (name: string): readonly string[] => {
  const clean = name.replace(/\s+/g, " ").trim();
  if (clean.length <= NAME_LIMIT) return [clean];
  return [clean, `${clean.slice(0, NAME_LIMIT - 1).trimEnd()}…`];
};

const escaped = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** `name` as a whole word: "Team 1" is not found inside "Team 10". */
const whole = (name: string): RegExp =>
  new RegExp(`(?<![\\p{L}\\p{N}])${escaped(name)}('s)?(?![\\p{L}\\p{N}…])`, "gu");

const capital = (word: string, before: string): string =>
  before === "" || /[.!?] $/.test(before) ? `Y${word.slice(1)}` : word;

export function sayYou(sentence: string, mine: string, other: string): string {
  if (POINTS_BACK.test(sentence)) return sentence;
  // The other team's name is set aside first: yours may be a part of it.
  const theirs = formsOf(other).find((form) => sentence.includes(form)) ?? "";
  let text = theirs === "" ? sentence : sentence.replaceAll(theirs, "\u0000");
  let fits = true;
  for (const form of formsOf(mine)) {
    text = text.replace(whole(form), (found: string, owns: string | undefined, ...rest) => {
      const at = rest[0] as number;
      const after = (rest[1] as string).slice(at + found.length);
      const before = (rest[1] as string).slice(0, at);
      if (NOT_FOR_YOU.test(after) || NOT_AFTER.test(before)) fits = false;
      const word = owns === undefined ? "you" : /^($|[.,;:!?])/.test(after) ? "yours" : "your";
      return capital(word, before);
    });
  }
  return fits ? text.replaceAll("\u0000", theirs) : sentence;
}

/** The story with "you" in the headline and sentence of your own game. */
export function inYourWords(story: WeekStory): WeekStory {
  const games = story.recap.games.map((told) => {
    const game = story.games[told.game];
    const sides = game === undefined ? [] : [game.first, game.second];
    const mine = sides.find((side) => side.team === story.mine);
    const other = sides.find((side) => side.team !== story.mine);
    if (mine === undefined || other === undefined) return told;
    return {
      ...told,
      headline: sayYou(told.headline, mine.name, other.name),
      text: sayYou(told.text, mine.name, other.name),
    };
  });
  return { ...story, recap: { ...story.recap, games } };
}
