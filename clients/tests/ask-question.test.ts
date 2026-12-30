/** The questions search answers (issue #3109): what was typed, and what it asks. */
import { describe, expect, it } from "vitest";

import { nameFinder, type NameRow } from "../src/site/find-names";
import { namedIn, readQuestion, type Asked, type Question } from "../src/site/ask";

const ROWS: readonly NameRow[] = [
  ["1", "Ja'Marr Chase", "WR", "CIN"],
  ["2", "Bijan Robinson", "RB", "ATL"],
  ["3", "Jahmyr Gibbs", "RB", "DET"],
  ["4", "Christian McCaffrey", "RB", "SF"],
  ["5", "Amon-Ra St. Brown", "WR", "DET"],
  ["6", "Josh Allen", "QB", "BUF"],
  ["7", "A.J. Brown", "WR", "PHI"],
  ["8", "Drake Maye", "QB", "NE"],
  ["9", "Drake London", "WR", "ATL"],
  ["10", "George Kittle", "TE", "SF"],
  ["11", "Isiah Pacheco", "RB", "KC"],
  ["12", "Bhayshul Tuten", "RB", "JAX"],
  ["13", "Quinshon Judkins", "RB", "CLE"],
  ["14", "Keenan Allen", "WR", "LAC"],
  ["15", "Chase Brown", "RB", "CIN"],
  ["16", "Brian Robinson Jr.", "RB", "SF"],
  ["17", "Buffalo Bills", "DEF", "BUF"],
  ["18", "Pittsburgh Steelers", "DEF", "PIT"],
  ["19", "Isaiah Likely", "TE", "BAL"],
  ["20", "Starling Newsome", "WR", "NYJ"],
  ["21", "Kenneth Walker III", "RB", "SEA"],
];
const find = nameFinder(ROWS);

/** "Gibbs|Bijan": the surname of each it may be, a slash between those who fit one name. */
const who = (asked: Asked): string => asked.fits.map((one) => one.playerId).join("/");
const said = (question: Question | null): string => {
  if (question === null) return "none";
  const { kind } = question;
  if (kind === "trade")
    return `trade ${question.give.map(who).join("+")} for ${question.get.map(who).join("+")}`;
  if (kind === "free") return `free ${question.position}`;
  if (kind === "player") return `${question.about} ${who(question.who)}`;
  return [kind, ...namedIn(question).map(who)].join(" ");
};

const TABLE: readonly (readonly [string, string])[] = [
  ["gibbs or bijan", "start 3 2"],
  ["Gibbs or Bijan?", "start 3 2"],
  ["start gibbs or bijan", "start 3 2"],
  ["Should I start Gibbs or Judkins this week?", "start 3 13"],
  ["who should i start gibbs or bijan", "start 3 2"],
  ["who should i start, gibbs, bijan or judkins", "start 3 2 13"],
  ["gibbs, bijan, judkins, cmc", "start 3 2 13 4"],
  ["gibbs vs bijan", "start 3 2"],
  ["gibbs vs. bijan", "start 3 2"],
  ["start gibbs over judkins", "start 3 13"],
  ["who do i flex, kittle or london", "start 10 9"],
  ["kittle or london in my flex", "start 10 9"],
  ["bills or steelers", "start 17 18"],
  ["the bills or the steelers", "start 17 18"],
  ["when do the bills play", "game 17"],
  // ESPN calls a defense "Bills D/ST", and so do our own next questions there.
  ["When do the Bills D/ST play?", "game 17"],
  ["who has the steelers defense", "owner 18"],
  ["bills d/st or steelers dst", "start 17 18"],
  ["who has the gibbs defense", "none"],
  ["who are the steelers playing", "game 18"],
  ["who has the bills", "owner 17"],
  ["amon-ra or ja’marr", "start 5 1"],
  ["chase or gibbs", "start 1 3"],
  ["brown or gibbs", "start 5/7/15 3"],
  ["brown or allen", "start 5/7/15 6/14"],
  ["josh allen or drake maye", "start 6 8"],
  ["brian robinson jr. or tuten", "start 16 12"],
  ["walker iii or tuten", "start 21 12"],
  ["gibbs for bijan", "trade 3 for 2"],
  ["trade gibbs for bijan and kittle", "trade 3 for 2+10"],
  ["should i trade gibbs for bijan", "trade 3 for 2"],
  ["give judkins + tuten for gibbs", "trade 13+12 for 3"],
  ["trade my gibbs, tuten and kittle for bijan & cmc", "trade 3+12+10 for 2+4"],
  ["drop pacheco for tuten", "drop 11 12"],
  ["should i drop pacheco for tuten?", "drop 11 12"],
  ["drop pacheco and add tuten", "drop 11 12"],
  ["add tuten for pacheco", "drop 11 12"],
  ["pick up tuten and drop pacheco", "drop 11 12"],
  ["add tuten drop pacheco", "drop 11 12"],
  ["who has gibbs", "owner 3"],
  ["who's got gibbs?", "owner 3"],
  ["who owns drake maye", "owner 8"],
  ["whose team is gibbs on", "owner 3"],
  ["is tuten free", "owner 12"],
  ["is tuten available in my league?", "owner 12"],
  ["is tuten on waivers", "owner 12"],
  ["tuten free", "owner 12"],
  ["gibbs", "all 3"],
  ["bijan", "all 2"],
  ["Jahmyr Gibbs", "all 3"],
  ["chase", "all 1"],
  ["should i start gibbs", "all 3"],
  ["gibbs points", "all 3"],
  ["how many points will gibbs score this week", "all 3"],
  ["when does gibbs play", "game 3"],
  ["who does gibbs play this week", "game 3"],
  ["what time is gibbs playing", "game 3"],
  ["gibbs next game", "game 3"],
  ["gibbs bye", "bye 3"],
  ["gibbs' bye week", "bye 3"],
  ["bijan's bye", "bye 2"],
  ["when is gibbs bye week", "bye 3"],
  ["is gibbs hurt", "health 3"],
  ["is gibbs playing", "health 3"],
  ["will gibbs play sunday", "health 3"],
  ["gibbs injury", "health 3"],
  ["how is gibbs", "health 3"],
  ["best free rb", "free RB"],
  ["best te available", "free TE"],
  ["who are the best free receivers", "free WR"],
  ["free kickers", "free K"],
  ["best defense on waivers", "free DEF"],
  ["top waiver wire qb", "free QB"],
  ["best available tight end this week?", "free TE"],
  ["who do i play", "game"],
  ["Who am I playing this week?", "game"],
  ["my score", "game"],
  ["what's my score", "game"],
  ["am i winning", "game"],
  ["who's my opponent", "game"],
  ["drake maye news", "news 8"],
  ["news on gibbs", "news 3"],
  ["any news about gibbs?", "news 3"],
  ["what happened to gibbs", "news 3"],
  // No question.
  ["", "none"],
  ["rankings", "none"],
  ["bills", "none"],
  ["buffalo bills", "none"],
  ["trade deadline", "none"],
  ["trade chart", "none"],
  ["start", "none"],
  ["start or sit", "none"],
  ["who to start", "none"],
  ["who should i start", "none"],
  ["waivers", "none"],
  ["lineup", "none"],
  ["best rb", "none"],
  ["free", "none"],
  ["rb", "none"],
  ["bye weeks", "none"],
  ["player news", "none"],
  ["news", "none"],
  ["gibb", "none"],
  ["gibbs bijan", "none"],
  ["gibbs and bijan", "none"],
  ["gibbs or", "none"],
  ["gibbs or b", "none"],
  ["gibbs or gibbs", "none"],
  ["gibbs or nobody", "none"],
  ["gibbs for", "none"],
  ["trade gibbs", "none"],
  ["drop pacheco", "none"],
  ["who has", "none"],
  ["allen", "none"],
  ["star", "none"],
  ["gibbs, bijan, judkins, cmc, kittle", "none"],
  ["who do i play next week", "none"],
];

describe("what search was asked", () => {
  it.each(TABLE)("%j", (typed, meant) => {
    expect(said(readQuestion(typed, find))).toBe(meant);
  });

  it("has eighty lines that ask or don't, twenty of them no question", () => {
    expect(TABLE.length).toBeGreaterThanOrEqual(80);
    expect(TABLE.filter(([, meant]) => meant === "none").length).toBeGreaterThanOrEqual(20);
  });
});
