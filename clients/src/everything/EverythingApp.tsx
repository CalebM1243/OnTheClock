/** "Everything" (/app/all/): every page in groups of what people want, what fits today
 * first, and a field that filters as you type. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { ESPN_CHOICE_KEY, loadChoice, YAHOO_CHOICE_KEY } from "../league/choice";
import { sampleAddress } from "../sample/pages";
import { useProbeState } from "../site/account-probe";
import { Icon } from "../site/Icon";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { ENTRIES, GROUPS, isNew, matching, type Entry } from "./entries";
import { noteOpened, opened } from "./opened";
import { fitting } from "./season";

export const ALL_PAGE = "/app/all/";
/** How many groups are open when the page is. */
const OPEN = 2;

interface Shared {
  readonly now: Date;
  readonly onOpen: (href: string) => void;
  /** Known to be signed out: the pages that need no account say so. */
  readonly signedOut: boolean;
}

function Row({ entry, now, onOpen, signedOut }: Shared & { readonly entry: Entry }): JSX.Element {
  return (
    <li>
      <a class="ota-row" href={entry.href} onClick={() => onOpen(entry.href)}>
        <span class="ota-mark">
          <Icon name={entry.icon} size={20} />
        </span>
        <span class="ota-words">
          <span class="ota-name">
            {entry.label}
            {isNew(entry, now) && <span class="ota-new">New</span>}
            {signedOut && entry.open && <span class="ota-new">No account needed</span>}
          </span>
          <span class="ota-line">{entry.line}</span>
        </span>
        <Icon name="chevron-right" size={18} />
      </a>
    </li>
  );
}

function List({ entries, ...shared }: Shared & { readonly entries: readonly Entry[] }) {
  return (
    <ul class="ota-list ots-list2">
      {entries.map((entry) => (
        <Row key={entry.href} entry={entry} {...shared} />
      ))}
    </ul>
  );
}

const byHref = (hrefs: readonly string[]): readonly Entry[] =>
  hrefs.flatMap((href) => ENTRIES.filter((e) => e.href === href));

function Titled(props: Shared & { readonly title: string; readonly hrefs: readonly string[] }) {
  const entries = byHref(props.hrefs);
  if (entries.length === 0) return null;
  return (
    <section class="ots-card" aria-label={props.title}>
      <h2>{props.title}</h2>
      <List entries={entries} now={props.now} onOpen={props.onOpen} signedOut={props.signedOut} />
    </section>
  );
}

/** Whether the League page has a league here, so its pages need no note. */
function connected(storage: TextStore): boolean {
  try {
    return (
      loadChoice(storage) !== null ||
      [ESPN_CHOICE_KEY, YAHOO_CHOICE_KEY].some((key) => storage.getItem(key) !== null)
    );
  } catch {
    return false; // blocked storage: say what the pages need
  }
}

/** What the League pages need, and to someone signed out, where to look around first. */
function LeagueNote({ signedOut }: { readonly signedOut: boolean }): JSX.Element {
  return (
    <p class="ota-note">
      The League pages need your league connected.
      {signedOut && (
        <>
          {" "}
          <a href={sampleAddress(null)}>Look around on a sample league.</a>
        </>
      )}
    </p>
  );
}

function Groups({ linked, ...shared }: Shared & { readonly linked: boolean }): JSX.Element {
  return (
    <>
      {GROUPS.map((group) => ({ group, entries: ENTRIES.filter((e) => e.group === group) }))
        .filter(({ entries }) => entries.length > 0)
        .map(({ group, entries }, at) => (
          <details key={group} class="ots-card ota-group" open={at < OPEN}>
            <summary>
              <h2>{group}</h2>
            </summary>
            {!linked && entries.some((e) => e.league) && (
              <LeagueNote signedOut={shared.signedOut} />
            )}
            <List entries={entries} {...shared} />
          </details>
        ))}
    </>
  );
}

function Found({ typed, ...shared }: Shared & { readonly typed: string }): JSX.Element {
  const entries = matching(typed);
  return (
    <section class="ots-card" aria-label="Found">
      <p role="status" class="ota-note">
        {entries.length === 0
          ? "No page fits that. Try a shorter word."
          : `${entries.length} ${entries.length === 1 ? "page" : "pages"}`}
      </p>
      <List entries={entries} {...shared} />
    </section>
  );
}

export function EverythingApp(props: {
  readonly storage: TextStore;
  readonly now?: Date;
}): JSX.Element {
  const [now] = useState(() => props.now ?? new Date());
  const [lately] = useState(() => opened(props.storage));
  const [typed, setTyped] = useState("");
  const [keyed] = useState(() => loadRemembered(props.storage).token !== "");
  const probe = useProbeState();
  const signedOut = !keyed && probe?.google === true && !probe.signedIn;
  const shared = { now, signedOut, onOpen: (href: string) => noteOpened(props.storage, href) };
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        help="everything"
        heading="Everything"
        line="Every page, by what you want to know."
      />
      <div class="ots-page">
        <label class="ota-search">
          <span class="ota-sr">Find a page</span>
          <input
            type="search"
            placeholder="Find a page"
            value={typed}
            onInput={(e) => setTyped(e.currentTarget.value)}
          />
        </label>
        {typed.trim() === "" ? (
          <>
            <Titled title="Good for today" hrefs={fitting(now)} {...shared} />
            <Titled title="Opened lately" hrefs={lately} {...shared} />
            <Groups linked={connected(props.storage)} {...shared} />
          </>
        ) : (
          <Found typed={typed} {...shared} />
        )}
      </div>
      <SiteFooter current={ALL_PAGE} />
    </div>
  );
}
