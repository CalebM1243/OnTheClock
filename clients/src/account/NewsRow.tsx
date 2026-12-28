/** What the dot beside Account points at: one row to What's new, until it is opened. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { hasNews } from "../site/whats-new";
import { NewsDot } from "../ui/SiteNav";

export function NewsRow(props: { readonly storage: TextStore }): JSX.Element | null {
  const [news] = useState(() => hasNews(props.storage, new Date()));
  // The list grows with every change: fetched only when there is a row to name it in.
  const [title, setTitle] = useState("");
  useEffect(() => {
    if (!news) return undefined;
    let live = true;
    void import("../site/whats-new-list").then(
      (list) => live && setTitle(list.WHATS_NEW[0]?.title ?? ""),
      () => undefined, // the row still opens the page
    );
    return () => {
      live = false;
    };
  }, [news]);
  if (!news) return null;
  return (
    <a class="ots-card ota-news" href="/app/new/">
      <NewsDot />
      <span>
        <b>What's new</b>
        <small>{title}</small>
      </span>
      <Icon name="chevron-right" size={18} />
    </a>
  );
}
