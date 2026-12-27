/** "What's new" (/app/new/): the changes a person would notice, newest first, by month. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Icon } from "../site/Icon";
import { PageHeader } from "../site/PageHeader";
import type { TextStore } from "../dashboard/remembered";
import { forVisitor, markNewsSeen, SIGNUP_OPENED, unseen } from "../site/whats-new";
import { WHATS_NEW, type WhatsNew } from "../site/whats-new-list";
import { NewsDot, SiteFooter } from "../ui/SiteNav";

export const NEWS_PAGE = "/app/new/";

/** "December 2026", from a YYYY-MM-DD date. */
export function monthName(date: string): string {
  const month = new Date(`${date.slice(0, 7)}-15T00:00:00Z`);
  return month.toLocaleDateString("en-US", { month: "long", year: "numeric", timeZone: "UTC" });
}

/** The entries in runs of one month each, in the order given. */
function byMonth(entries: readonly WhatsNew[]): [string, WhatsNew[]][] {
  const months = new Map<string, WhatsNew[]>();
  for (const entry of entries) {
    const name = monthName(entry.date);
    months.set(name, [...(months.get(name) ?? []), entry]);
  }
  return [...months];
}

export function NewApp(props: {
  readonly storage: TextStore;
  readonly entries?: readonly WhatsNew[];
  /** For tests: the day sign-up opened. */
  readonly opened?: string | null;
}): JSX.Element {
  const entries = props.entries ?? WHATS_NEW;
  const [shown] = useState(() =>
    forVisitor(props.storage, entries, props.opened === undefined ? SIGNUP_OPENED : props.opened),
  );
  // Read before the effect below marks everything seen.
  const [fresh] = useState(() => unseen(props.storage, new Date(), entries));
  useEffect(() => markNewsSeen(props.storage, entries), [props.storage, entries]);
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="What's new" line="What changed that you might notice." />
      <div class="ots-page">
        {shown.length === 0 && (
          <p class="ots-card">Nothing new yet. The guide shows what's here.</p>
        )}
        {byMonth(shown).map(([month, list]) => (
          <section key={month} class="ots-card" aria-label={month}>
            <h2>{month}</h2>
            <ul class="otn-list ots-list2">
              {list.map((entry) => (
                <li key={entry.title}>
                  <a class="otn-row" href={entry.href}>
                    <span class="otn-words">
                      <span class="otn-title">
                        {fresh.includes(entry) && <NewsDot />}
                        {entry.title}
                      </span>
                      <span class="otn-text">{entry.text}</span>
                    </span>
                    <Icon name="chevron-right" size={18} />
                  </a>
                </li>
              ))}
            </ul>
          </section>
        ))}
      </div>
      <SiteFooter current={NEWS_PAGE} />
    </div>
  );
}
