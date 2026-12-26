/** The end: their grade beside ours, whether our guesses held, and where to go next. */
import type { JSX, Ref } from "preact";

import { percent } from "../core/format";
import { googleStartHref, type AccountProbe } from "../site/account-probe";
import { BrowserFirst } from "../ui/BrowserFirst";
import { PlayerCell } from "../ui/PlayerPic";
import type { Ending } from "./data";
import { signInWords } from "../dashboard/front/sign-in-words";
import { practiceAfterTry, type TryPlace } from "./link";
import { player } from "./TurnView";
import { chanceWords, fateWords, guesses, verdict, type Guess } from "./words";

function Grade(props: { readonly title: string; readonly ending: Ending }): JSX.Element {
  return (
    <div class="ots-card">
      <p class="try-line">{props.title}</p>
      <span class="try-grade">{props.ending.result.grade}</span>
      <p>{chanceWords(props.ending)}</p>
    </div>
  );
}

function Guessed(props: { readonly rows: readonly Guess[] }): JSX.Element {
  return (
    <ul class="try-list">
      {props.rows.map((guess) => (
        <li class="try-row" key={`${guess.at}-${guess.passed.playerId}`}>
          <PlayerCell player={player(guess.passed)} source="sleeper" size="s" />
          <span>
            {guess.passed.chance === null ? "" : `${percent(guess.passed.chance)}, `}
            {fateWords(guess)}
          </span>
        </li>
      ))}
    </ul>
  );
}

function HeldUp(props: { readonly ending: Ending }): JSX.Element {
  const found = guesses(props.ending);
  return (
    <section class="ots-card">
      <h2>Did our guesses hold up?</h2>
      <p>{found.summary}</p>
      <Guessed rows={found.top} />
      <details>
        <summary>The other {found.rest.length}</summary>
        <Guessed rows={found.rest} />
      </details>
      <p class="try-line">
        The computer teams draft the way our pick model expects, so guesses fit better here than in
        a real room.
      </p>
    </section>
  );
}

function Actions(props: {
  readonly account: AccountProbe | null;
  readonly place: TryPlace;
  readonly onAgain: () => void;
}): JSX.Element {
  const { account } = props;
  const practice = practiceAfterTry(props.place);
  // `tried=1` lets a new account be counted as one that came from a tried draft.
  const toGoogle = account !== null && account.google && !account.signedIn;
  const signIn = toGoogle ? `${googleStartHref(practice)}&tried=1` : practice;
  const finish = (
    <a class="ot-btn" data-kind="primary" data-wrap="true" href={signIn}>
      {account?.signedIn === true ? "Finish this draft" : "Sign in and finish this draft"}
    </a>
  );
  return (
    <div class="try-actions">
      {toGoogle ? <BrowserFirst href={signIn}>{finish}</BrowserFirst> : finish}
      <p class="try-line">
        Rounds 5 to 15, any player you like.{" "}
        {account?.signedIn === false && signInWords(account.signup).note}
      </p>
      <a class="ot-btn" data-wrap="true" href="/app/">
        Use it with my real league: Sleeper or ESPN, free
      </a>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={props.onAgain}>
        Try again
      </button>
    </div>
  );
}

export function ResultView(props: {
  readonly ending: Ending;
  readonly ours: Ending;
  readonly account: AccountProbe | null;
  readonly heading: Ref<HTMLHeadingElement>;
  readonly place: TryPlace;
  readonly onAgain: () => void;
}): JSX.Element {
  const { ending, ours } = props;
  const said = verdict(ending, ours);
  return (
    <>
      <div class="try-clock">
        <h2 ref={props.heading} tabIndex={-1}>
          Your team is in
        </h2>
        {said !== "" && <p class="ots-kicker">{said}</p>}
      </div>
      <div class="try-two">
        <Grade title="Your four picks" ending={ending} />
        <Grade title="Our pick each time" ending={ours} />
      </div>
      <p class="try-line">
        The computer filled your last 11 rounds. Grades use our own player numbers.
      </p>
      <HeldUp ending={ending} />
      <details class="ots-card">
        <summary>Your whole team</summary>
        <ol class="try-list">
          {ending.result.team.map((p) => (
            <li key={p.pickNo}>
              <PlayerCell player={player(p)} source="sleeper" size="s" />
            </li>
          ))}
        </ol>
      </details>
      <Actions account={props.account} place={props.place} onAgain={props.onAgain} />
    </>
  );
}
