/** The handcuffs page's frame: the list the page was drawn with, or else read it. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Handcuffs } from "../core/api.gen";
import { HandcuffsPage } from "./HandcuffsPage";
import { looksLikeList, loadList, type ListFetch } from "./load";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { wasSignedIn } from "../site/signed-in-note";
import type { Read, Reader } from "./YoursCard";

export function HandcuffsApp(props: {
  readonly serverUrl: string;
  readonly fetch: ListFetch;
  readonly storage: TextStore;
  readonly drawn?: unknown;
}): JSX.Element {
  const { serverUrl, fetch } = props;
  const drawn = looksLikeList(props.drawn) ? props.drawn : null;
  const [list, setList] = useState<Handcuffs | null>(drawn);
  // The read came back without a list: the page stops keeping room for what needs one.
  const [missing, setMissing] = useState(false);
  useEffect(() => {
    if (drawn !== null) return;
    let live = true;
    void loadList(fetch, serverUrl).then((read) => {
      if (!live) return;
      if (read === null) setMissing(true);
      else setList(read);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, drawn]);
  // Whether this browser will get "Your running backs": the page keeps its room until then.
  const expects = loadRemembered(props.storage).token !== "" || wasSignedIn(props.storage);
  const Mine = useReader(props.storage, expects);
  const [read, setRead] = useState<Read | null>(null);
  return (
    <>
      {Mine === null ? null : <Mine {...props} onRead={setRead} />}
      <HandcuffsPage
        list={list}
        missing={missing}
        room={expects}
        {...(read === null ? {} : { words: read.words, yours: read.card })}
      />
    </>
  );
}

/** The code for "Your running backs", fetched only for someone with a key or signed in
 * before: the public page stays as light as it was. */
function useReader(storage: TextStore, expects: boolean): typeof Reader | null {
  const [found, setFound] = useState<{ Reader: typeof Reader } | null>(null);
  useEffect(() => {
    if (!expects) return undefined;
    let live = true;
    void import("./YoursCard").then(
      (code) => {
        if (live) setFound({ Reader: code.Reader });
      },
      () => undefined,
    );
    return () => {
      live = false;
    };
  }, [storage, expects]);
  return found?.Reader ?? null;
}
