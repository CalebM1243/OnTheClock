/** "What's new" (/app/new/): the week's best three first, then its new pages in a line
 * each, and its smaller changes folded away. */
import type { JSX } from "preact";
import { useEffect, useState } from "preact/hooks";

import { Icon, type IconName } from "../site/Icon";
import { PageHeader } from "../site/PageHeader";
import type { TextStore } from "../dashboard/remembered";
import { forVisitor, markNewsSeen, SIGNUP_OPENED, unseen } from "../site/whats-new";
import { groupOf, WHATS_NEW, type Group, type WhatsNew } from "../site/whats-new-list";
import { NewsDot, SiteFooter } from "../ui/SiteNav";
import { weeksOf, type Grouped, type Weeks } from "./weeks";

export const NEWS_PAGE = "/app/new/";

/** One change on one line, opening its page. */
function Line(props: { readonly entry: WhatsNew; readonly fresh: boolean }): JSX.Element {
  const { entry } = props;
  return (
    <li>
      <a class="otn-row" href={entry.href}>
        <span class="otn-title">
          {props.fresh && <NewsDot />}
          {entry.title}
        </span>
        <Icon name="chevron-right" size={18} />
      </a>
    </li>
  );
}

function Lines(props: {
  readonly groups: readonly Grouped[];
  readonly fresh: readonly WhatsNew[];
}): JSX.Element {
  return (
    <>
      {props.groups.map(({ group, entries }) => (
        <div key={group}>
          <h3 class="otn-group">{group}</h3>
          <ul class="otn-list ots-list2">
            {entries.map((entry) => (
              <Line key={entry.title} entry={entry} fresh={props.fresh.includes(entry)} />
            ))}
          </ul>
        </div>
      ))}
    </>
  );
}

const PICTURES: Readonly<Record<Group, IconName>> = {
  "Your league": "trophy",
  Players: "users",
  NFL: "clock",
  Draft: "clipboard-list",
  Alerts: "timer",
  "Small things": "check",
};

/** One of the week's best: a picture, its sentence and a button. */
function Best(props: { readonly entry: WhatsNew; readonly fresh: boolean }): JSX.Element {
  const { entry } = props;
  return (
    <li class="otn-best">
      <Icon name={PICTURES[groupOf(entry)]} size={28} />
      <div class="otn-words">
        <h3 class="otn-title">
          {props.fresh && <NewsDot />}
          {entry.title}
        </h3>
        <p class="otn-text">{entry.text}</p>
      </div>
      <a class="otn-open" href={entry.href} aria-label={`Open: ${entry.title}`}>
        Open
      </a>
    </li>
  );
}

function ThisWeek(props: {
  readonly weeks: Weeks;
  readonly fresh: readonly WhatsNew[];
}): JSX.Element {
  const { best, pages, smaller } = props.weeks;
  const count = smaller.reduce((sum, { entries }) => sum + entries.length, 0);
  const more = best.length + pages.length > 0;
  return (
    <section class="ots-card" aria-labelledby="otn-week">
      <h2 id="otn-week">This week</h2>
      {!more && count === 0 && <p>Nothing new in the last seven days.</p>}
      {best.length > 0 && (
        <ul class="otn-list otn-bests">
          {best.map((entry) => (
            <Best key={entry.title} entry={entry} fresh={props.fresh.includes(entry)} />
          ))}
        </ul>
      )}
      <Lines groups={pages} fresh={props.fresh} />
      {count > 0 && more && (
        <details class="otn-smaller">
          <summary>{`${count} smaller ${count === 1 ? "change" : "changes"}`}</summary>
          <Lines groups={smaller} fresh={props.fresh} />
        </details>
      )}
      {!more && <Lines groups={smaller} fresh={props.fresh} />}
    </section>
  );
}

export function NewApp(props: {
  readonly storage: TextStore;
  readonly entries?: readonly WhatsNew[];
  /** For tests: the day sign-up opened. */
  readonly opened?: string | null;
  readonly now?: Date;
}): JSX.Element {
  const entries = props.entries ?? WHATS_NEW;
  const [shown] = useState(() =>
    forVisitor(props.storage, entries, props.opened === undefined ? SIGNUP_OPENED : props.opened),
  );
  // Read before the effect below marks everything seen.
  const [now] = useState(() => props.now ?? new Date());
  const [fresh] = useState(() => unseen(props.storage, now, entries));
  useEffect(() => markNewsSeen(props.storage, entries), [props.storage, entries]);
  const weeks = weeksOf(shown, now);
  return (
    <div class="ots-frame">
      <PageHeader page={null} heading="What's new" line="What changed that you might notice." />
      <div class="ots-page">
        {shown.length === 0 && (
          <p class="ots-card">Nothing new yet. The guide shows what's here.</p>
        )}
        {shown.length > 0 && <ThisWeek weeks={weeks} fresh={fresh} />}
        {weeks.earlier.map((week) => (
          <details key={week.name} class="ots-card otn-earlier">
            <summary>{week.name}</summary>
            <Lines groups={week.groups} fresh={fresh} />
          </details>
        ))}
      </div>
      <SiteFooter current={NEWS_PAGE} />
    </div>
  );
}
