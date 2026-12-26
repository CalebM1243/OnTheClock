/** A practice draft without an account: four picks against the computer, then the result.
 * Every answer was made ahead by the server; nothing is stored in the browser. */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { AccountProbe } from "../site/account-probe";
import { Logo } from "../ui/common";
import { SiteFooter } from "../ui/SiteNav";
import { Between } from "./Between";
import type { TryFetch } from "./data";
import { Intro } from "./Intro";
import { ResultView } from "./ResultView";
import { TurnView } from "./TurnView";
import { useVisit, type Visit } from "./useVisit";
import { numbersWords } from "./words";

export interface TryProps {
  readonly fetch: TryFetch;
  readonly probe: () => Promise<AccountProbe | null>;
  readonly reducedMotion: boolean;
}

function Resting(): JSX.Element {
  return (
    <section class="ots-card">
      <h2>The quick draft is resting</h2>
      <p>Sign in to practice.</p>
      <div class="try-actions">
        <a class="ot-btn" data-kind="primary" href="/app/practice/">
          Sign in to practice
        </a>
        <a class="ot-btn" href="/app/">
          Go to the front page
        </a>
      </div>
    </section>
  );
}

function Screen(props: {
  readonly visit: Visit;
  readonly account: AccountProbe | null;
}): JSX.Element {
  const { visit } = props;
  const { view } = visit;
  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => {
    if (visit.moved) heading.current?.focus({ preventScroll: true });
  }, [view]);
  if (view.kind === "resting") return <Resting />;
  if (view.kind === "failed") {
    return (
      <section class="ots-card" role="alert">
        <p>That didn't load.</p>
        <button type="button" class="ot-btn" data-kind="primary" onClick={visit.retry}>
          Try again
        </button>
      </section>
    );
  }
  if (view.kind === "board") {
    return <TurnView board={view.board} heading={heading} onPick={visit.pick} />;
  }
  if (view.kind === "result") {
    return (
      <ResultView
        ending={view.ending}
        ours={view.ours}
        account={props.account}
        place={view.place}
        heading={heading}
        onAgain={visit.again}
      />
    );
  }
  if (view.kind === "between" && view.picks.length > 0) {
    return <Between picks={view.picks} onDone={visit.arrive} />;
  }
  // The first screen says what the page is; after a move it is only a wait.
  return visit.moved ? <p class="ots-status">Loading…</p> : <Intro />;
}

export function TryApp(props: TryProps): JSX.Element {
  const visit = useVisit(props.fetch, props.reducedMotion);
  const [account, setAccount] = useState<AccountProbe | null>(null);
  useEffect(() => {
    void props.probe().then(setAccount);
  }, []);
  const { facts } = visit;
  return (
    <div class="ots-frame try-frame">
      <header class="ots-header">
        <h1>
          <a class="try-brand" href="/app/">
            <Logo size={24} /> Handcuff
          </a>
        </h1>
      </header>
      {visit.expired && <p class="try-line">That draft has expired. Here is a fresh one.</p>}
      <Screen visit={visit} account={account} />
      {facts !== null && visit.view.kind !== "resting" && (
        <p class="ots-footer">
          {numbersWords(facts.numbersFrom)}{" "}
          {facts.standsIn && "Last season's numbers stand in for this season's."}
        </p>
      )}
      <SiteFooter />
    </div>
  );
}
