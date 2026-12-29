/** Depth chart watch (issue #2707): who moved up or down a club's chart, newest first. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TagsFetch } from "../core/tags";
import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { PageHeader } from "../site/PageHeader";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { DepthView } from "./DepthView";

export interface DepthWatchProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch & TagsFetch;
  /** The club a team page sent the reader here for, "" for all. */
  readonly club?: string;
  /** How far back to look: 30 from a team page's "Moved this month", else 60. */
  readonly days?: number;
}

export function DepthWatchApp(props: DepthWatchProps): JSX.Element {
  const { storage } = props;
  const [token, setToken] = useState(() => loadRemembered(storage).token);
  const [locked, setLocked] = useState(false);
  const signedOut = useSignedOut(token, locked);
  if (signedOut) {
    const useKey = (key: string): void => {
      saveRemembered(storage, { ...loadRemembered(storage), token: key });
      setToken(key);
      setLocked(false);
    };
    return <SignInPage page="depth" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Depth chart watch" line="Who moved up or down." />
      <DepthView {...props} token={token} onNeedsKey={() => setLocked(true)} />
      <SiteFooter from="depth-watch" />
    </div>
  );
}
