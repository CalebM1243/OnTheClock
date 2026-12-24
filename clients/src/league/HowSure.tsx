/**
 * One plain line saying how sure the advice on a tab is, in words that stay true: only
 * the Sleeper lineup advice has been shown to beat the most active managers. Everything
 * else says what it is: not proven, estimates only, or tested only on made-up leagues.
 */
import type { JSX } from "preact";

import type { Platform } from "./load";

export type Sureness =
  | {
      readonly tab: "lineup";
      readonly platform: Platform | undefined;
      readonly guillotine: boolean;
      readonly weeklySource: string | undefined;
    }
  | { readonly tab: "waivers"; readonly lateBid: boolean };

export function howSureText(what: Sureness): string {
  if (what.tab === "waivers") {
    return what.lateBid
      ? "How sure: the bid rule was tested on made-up leagues and replayed 2025 Sleeper leagues. Not tested on ESPN managers, and real managers who bid this way early haven't won more."
      : "How sure: not proven to beat competitive managers.";
  }
  // Stand-in numbers (our own estimate, or season averages) were never tested this way.
  if (what.guillotine || what.weeklySource === "own" || what.weeklySource === "form") {
    return "How sure: estimates only.";
  }
  if (what.platform === "espn") {
    return "How sure: the same method gained about 0.9 points a week on Sleeper leagues. Not tested on ESPN leagues.";
  }
  return "How sure: tested. About +0.9 points a week against competitive managers, if you check before every kickoff.";
}

/** The short form of `howSureText`, for the one line of the closed fold on This week. Each
 * case is decided in the same place as its sentence, so the two cannot differ. */
export function howSureShort(what: Sureness): string {
  if (what.tab === "waivers") {
    return what.lateBid ? "tested on made-up and replayed leagues" : "not proven";
  }
  if (what.guillotine || what.weeklySource === "own" || what.weeklySource === "form") {
    return "estimates only";
  }
  return what.platform === "espn" ? "tested on Sleeper leagues only" : "tested";
}

/** `about` names what the line is about, where two of them stand under each other. */
export function HowSure(props: { readonly what: Sureness; readonly about?: string }): JSX.Element {
  const text = howSureText(props.what);
  return (
    <p class="otl-sure">
      {props.about === undefined
        ? text
        : text.replace("How sure:", `How sure about ${props.about}:`)}
    </p>
  );
}
