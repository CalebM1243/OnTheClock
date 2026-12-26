/** The handcuffs page's frame: the list the page was drawn with, or else read it. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { Handcuffs } from "../core/api.gen";
import { HandcuffsPage } from "./HandcuffsPage";
import { looksLikeList, loadList, type ListFetch } from "./load";

export function HandcuffsApp(props: {
  readonly serverUrl: string;
  readonly fetch: ListFetch;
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
  return <HandcuffsPage list={list} missing={missing} />;
}
