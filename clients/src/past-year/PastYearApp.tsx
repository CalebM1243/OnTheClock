/**
 * Draft a past year (issue #3108), at `/app/past-year/`: a finished year since 2015 drafted
 * against computer teams, then its season week by week. A game: no advice in it, and
 * nothing said about our advice.
 */
import type { JSX } from "preact";
import { useEffect, useMemo, useState } from "preact/hooks";

import type { PastYearResult } from "../core/api.gen";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { focusHeading } from "../site/AgainButton";
import { PageHeader } from "../site/PageHeader";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { firstChoices, keepGoing, loadGoing, tabStore, type Choices, type Going } from "./choices";
import { loadBefore, type Door } from "./load";
import { Room } from "./Room";
import { Setup } from "./Setup";

export interface PastYearAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: LeagueFetch;
}

export function PastYearApp(props: PastYearAppProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState<boolean | null>(null);
  const signedOut = useSignedOut(token, locked !== null);
  const useKey = (key: string): void => {
    saveRemembered(storage, { ...loadRemembered(storage), token: key });
    setToken(key);
    setLocked(null);
  };
  if (signedOut) {
    return <SignInPage page="past-year" wrongKey={locked === true} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Draft a past year"
        help="past-year"
        line="Draft an old season, then see how your team did."
      />
      <div class="ots-page">
        <Drafts {...props} token={token} onLock={setLocked} />
      </div>
      <SiteFooter />
    </div>
  );
}

interface Start {
  readonly choices: Choices;
  readonly going: Going | null;
  /** Tells one draft from the next. */
  readonly nth: number;
}

function Drafts(
  props: PastYearAppProps & {
    readonly token: string;
    readonly onLock: (wrong: boolean) => void;
  },
): JSX.Element {
  const { fetch, serverUrl, token, storage } = props;
  const door = useMemo((): Door => ({ fetch, serverUrl, token }), [fetch, serverUrl, token]);
  const [tab] = useState(tabStore);
  const [start, setStart] = useState<Start | null>(() => {
    const going = loadGoing(tab);
    return going === null ? null : { choices: going.choices, going, nth: 0 };
  });
  const [last, setLast] = useState<Choices | null>(null);
  const [before, setBefore] = useState<readonly PastYearResult[]>([]);
  useEffect(() => {
    if (start === null) void loadBefore(door).then(setBefore);
  }, [door, start === null]);
  const begin = (choices: Choices): void => {
    keepGoing(tab, null);
    setLast(choices);
    setStart({ choices, going: null, nth: (start?.nth ?? 0) + 1 });
    focusHeading();
  };
  if (start === null) {
    return <Setup first={last ?? firstChoices(storage)} before={before} onStart={begin} />;
  }
  const setup = (): void => {
    keepGoing(tab, null);
    setStart(null);
    focusHeading();
  };
  return (
    <>
      <Room
        key={start.nth}
        door={door}
        tab={tab}
        choices={start.choices}
        going={start.going}
        onLock={props.onLock}
        onSameYear={begin}
        onSetup={setup}
      />
      <button type="button" class="ot-btn otpy-leave" data-kind="quiet" onClick={setup}>
        Start over
      </button>
    </>
  );
}
