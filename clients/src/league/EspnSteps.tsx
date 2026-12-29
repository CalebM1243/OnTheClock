/**
 * How an ESPN league gets here, for someone who has none yet. ESPN shares a private league
 * with nobody but the person's own browser, so the extension reads it, once, on a computer.
 * On a computer: the three steps, in order. On a phone, the one step is sending the link to a
 * computer. Meanwhile the page looks by itself, so the league opens once it has been read.
 */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { EXTENSION_PAGE, shareLink } from "../getext/load";
import { NeedsChrome } from "../getext/NeedsChrome";
import { askAccountAgain } from "../site/account-probe";
import { useHasExtension } from "../ui/GetExtension";
import { isBetweenSeasons } from "./kickoff";
import { platformLink } from "./platform-link";
import { inOtherBrowser, onPhone, sharing, useKeepLooking, useLookOnReturn } from "./to-computer";

/** February to September. */
const renewalMonth = (day: Date): boolean => day.getMonth() >= 1 && day.getMonth() <= 8;

/** In January there is nothing to hurry for. From February {@link NotRenewed} has the
 * line to say instead: never both. */
function NoHurry(props: { readonly now: number }): JSX.Element | null {
  if (!isBetweenSeasons(props.now) || renewalMonth(new Date(props.now))) return null;
  return (
    <p class="otl-note">
      The season is over, so there is no hurry. Set this up now to look back, or before your next
      draft.
    </p>
  );
}

/** Before a league is renewed, ESPN's site asks for a season that doesn't exist yet, so
 * last season's has to be asked for. Shown from February to September, while no league of
 * this season has been found. */
export function NotRenewed(props: {
  readonly leagueId: string | null;
  readonly now: number;
}): JSX.Element | null {
  const today = new Date(props.now);
  if (!renewalMonth(today)) return null;
  const page = props.leagueId === null ? null : platformLink("espn", props.leagueId);
  return (
    <p class="otl-note">
      {page === null ? (
        "Not renewed yet? On ESPN, pick last season on your league's page."
      ) : (
        <>
          Not renewed yet?{" "}
          <a href={`${page}&seasonId=${today.getFullYear() - 1}`} target="_blank" rel="noopener">
            Open last season's league on ESPN
          </a>
        </>
      )}
    </p>
  );
}

/** The one step left for someone whose extension is set up. */
function OpenStep(props: { readonly phone: boolean; readonly only?: boolean }): JSX.Element {
  return (
    <li>
      <strong>Open your league on ESPN</strong>
      <span>Your team or the league home. A few seconds later it is here too.</span>
      {props.phone ? null : (
        <a
          class="ot-btn"
          data-kind={props.only === true ? "primary" : undefined}
          href="https://fantasy.espn.com/football/"
          target="_blank"
          rel="noopener"
        >
          Go to ESPN
        </a>
      )}
    </li>
  );
}

function Steps(props: {
  readonly phone: boolean;
  /** Safari or Firefox: the button to get the extension is not the thing to press. */
  readonly other: boolean;
}): JSX.Element {
  return (
    <ol class="otl-set-steps">
      <li>
        <strong>Get the Chrome extension</strong>
        <span>It takes about two minutes, once.</span>
        {props.phone ? null : (
          <a
            class="ot-btn"
            data-kind={props.other ? undefined : "primary"}
            href={EXTENSION_PAGE}
            target="_blank"
            rel="noopener"
          >
            Get the extension
          </a>
        )}
      </li>
      <li>
        <strong>Sign in to it</strong>
        <span>With the same Google account as here.</span>
      </li>
      <OpenStep phone={props.phone} />
    </ol>
  );
}

/** The last step alone, and the full steps a tap away for another computer. */
function Returning(props: { readonly phone: boolean; readonly other: boolean }): JSX.Element {
  const [all, setAll] = useState(false);
  if (all) return <Steps phone={props.phone} other={props.other} />;
  return (
    <>
      <ol class="otl-set-steps">
        <OpenStep phone={props.phone} only={!props.other} />
      </ol>
      <button type="button" class="ot-btn" data-kind="quiet" onClick={() => setAll(true)}>
        Set up another computer
      </button>
    </>
  );
}

/** Passes the extension page's link on, and says how that went. */
export function SendLink(): JSX.Element {
  const [said, setSaid] = useState("");
  return (
    <>
      <button
        type="button"
        class="ot-btn"
        data-kind="primary"
        onClick={() => {
          void shareLink({ url: `${location.origin}${EXTENSION_PAGE}`, ...sharing() }).then(
            setSaid,
          );
        }}
      >
        Send the link to my computer
      </button>
      <p class="otl-start-said" role="status">
        {said}
      </p>
    </>
  );
}

function SendToComputer(props: { readonly returning: boolean }): JSX.Element {
  return (
    <>
      <p class="otl-start-say">
        {props.returning ? (
          <>
            <strong>Open your league on your computer.</strong> Then it is on this phone too.
          </>
        ) : (
          <>
            <strong>ESPN needs a computer, once.</strong> After that your league is on this phone
            too.
          </>
        )}
      </p>
      <SendLink />
    </>
  );
}

export function EspnSteps(props: {
  /** `byItself`: nobody pressed anything, so a failure is not worth a word. */
  readonly onLook: (byItself?: boolean) => void;
  /** This browser has had an ESPN league before: the extension is set up. */
  readonly returning?: boolean;
  /** Tests say which; the browser's own answer by default. */
  readonly phone?: boolean;
  /** Tests say which: Safari or Firefox on a computer. */
  readonly chrome?: boolean;
  /** The ESPN league used here last, for the way to last season. */
  readonly lastLeague?: string | null;
  readonly now?: number | undefined;
}): JSX.Element {
  const has = useHasExtension();
  const returning = props.returning === true || has;
  const phone = props.phone ?? onPhone();
  const other = !phone && (props.chrome ?? inOtherBrowser());
  const look = (): void => {
    // The steps before the last are done once the extension has signed in: the server knows.
    if (!has) void askAccountAgain();
    props.onLook(true);
  };
  useLookOnReturn(look);
  useKeepLooking(look);
  const now = props.now ?? Date.now();
  return (
    <div class="otl-espn">
      <NoHurry now={now} />
      {phone ? <SendToComputer returning={returning} /> : null}
      {phone ? <h3>On the computer</h3> : null}
      {other ? (
        <NeedsChrome
          class="otl-needs-chrome"
          url={`${location.origin}/app/league/#lineup/espn`}
          copy={sharing().copy}
        />
      ) : null}
      {returning ? (
        <Returning phone={phone} other={other} />
      ) : (
        <Steps phone={phone} other={other} />
      )}
      <NotRenewed leagueId={props.lastLeague ?? null} now={now} />
      <p class="otl-espn-look">
        <span>Your league opens here by itself.</span>
        <button type="button" class="ot-btn" onClick={() => props.onLook()}>
          Look again
        </button>
      </p>
    </div>
  );
}
