/** What the dot beside Account points at: one row to What's new, until it is opened. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { hasNews } from "../site/whats-new";
import { WHATS_NEW } from "../site/whats-new-list";
import { NewsDot } from "../ui/SiteNav";

export function NewsRow(props: { readonly storage: TextStore }): JSX.Element | null {
  const [news] = useState(() => hasNews(props.storage, new Date()));
  if (!news) return null;
  return (
    <a class="ots-card ota-news" href="/app/new/">
      <NewsDot />
      <span>
        <b>What's new</b>
        <small>{WHATS_NEW[0]?.title}</small>
      </span>
      <Icon name="chevron-right" size={18} />
    </a>
  );
}
