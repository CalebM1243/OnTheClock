/** "Links you shared": the week recaps sent as links, each to be taken back (#2151). */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { SharedLink } from "../core/api.gen";
import { plainProblem } from "../site/Problem";
import { useAccountProbe } from "../site/account-probe";
import {
  dayText,
  deleteRecapLink,
  loadRecapLinks,
  type AccountFetch,
  type LoadedRecapLinks,
} from "./load";

const RELOAD = "Reload the page and sign in.";

export interface RecapLinksProps {
  readonly serverUrl: string;
  readonly fetch: AccountFetch;
  readonly token: string;
  readonly onChange: () => void;
}

/** Nothing while the switch is off for this account. */
export function RecapLinks(props: RecapLinksProps): JSX.Element | null {
  return useAccountProbe()?.recapLink === true ? <Card {...props} /> : null;
}

function Card(props: RecapLinksProps): JSX.Element {
  const { serverUrl, fetch, token } = props;
  const [loaded, setLoaded] = useState<LoadedRecapLinks | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  useEffect(() => {
    let live = true;
    void loadRecapLinks(fetch, serverUrl, token).then((result) => {
      if (live) setLoaded(result);
    });
    return () => {
      live = false;
    };
  }, []);
  const takeBack = (link: SharedLink): void => {
    setBusy(link.id);
    setProblem(null);
    void deleteRecapLink(fetch, serverUrl, token, link.id).then((result) => {
      setBusy(null);
      if (result.kind !== "deleted") {
        setProblem(result.kind === "problem" ? result.message : RELOAD);
        return;
      }
      setLoaded((now) =>
        now?.kind === "ok" ? { kind: "ok", links: now.links.filter((l) => l !== link) } : now,
      );
      props.onChange(); // the counts above
    });
  };
  return (
    <section class="ots-card" aria-labelledby="ota-links">
      <h2 id="ota-links">Links you shared</h2>
      <Links loaded={loaded} busy={busy} onTakeBack={takeBack} />
      {problem !== null && (
        <p class="otd-problem" role="alert">
          {problem}
        </p>
      )}
    </section>
  );
}

function Links(props: {
  readonly loaded: LoadedRecapLinks | null;
  readonly busy: string | null;
  readonly onTakeBack: (link: SharedLink) => void;
}): JSX.Element {
  const { loaded, busy } = props;
  if (loaded === null) return <p class="ots-status">Loading…</p>;
  if (loaded.kind !== "ok") {
    const why = loaded.kind === "problem" ? plainProblem(loaded.message).sentence : RELOAD;
    return <p class="ots-meaning">{why}</p>;
  }
  if (loaded.links.length === 0) return <p>None. Week recap has "Send as a link".</p>;
  return (
    <ul class="ots-notes">
      {loaded.links.map((link) => (
        <li key={link.id}>
          <a href={`/app/recap/?id=${link.id}`}>
            Week {link.week}, {link.season}
          </a>
          {link.leagueName === null ? "" : `, ${link.leagueName}`}: ends {dayText(link.expires)}.{" "}
          <button type="button" disabled={busy !== null} onClick={() => props.onTakeBack(link)}>
            {busy === link.id ? "Taking back…" : "Take back"}
          </button>
        </li>
      ))}
    </ul>
  );
}
