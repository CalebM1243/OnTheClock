/** Who went where (issue #2209): what Sleeper's list has moved, newest first. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, saveRemembered, type TextStore } from "../dashboard/remembered";
import type { KeepersFetch } from "../keepers/ask";
import { PageHeader } from "../site/PageHeader";
import { SignInPage, useSignedOut } from "../site/SignInGate";
import { SiteFooter } from "../ui/SiteNav";
import { MovesView } from "./MovesView";

export interface MovesAppProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: KeepersFetch;
}

export function MovesApp(props: MovesAppProps): JSX.Element {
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
    return <SignInPage page="moves" wrongKey={locked && token !== ""} onKey={useKey} />;
  }
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="Who went where" line="Since we started looking." />
      <MovesView {...props} token={token} onNeedsKey={() => setLocked(true)} />
      <SiteFooter from="moves" />
    </div>
  );
}
