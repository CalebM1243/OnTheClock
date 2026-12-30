/**
 * Team names (#2235), at `/app/team-names/`: names made from the person's own players, from
 * any player typed, or by theme. The themes are drawn into the built HTML (`draw.tsx`), so
 * the page reads without scripts.
 */
import type { JSX } from "preact";
import { Problem } from "../site/Problem";
import { useEffect, useRef, useState } from "preact/hooks";

import type { TextStore } from "../dashboard/remembered";
import type { LeagueFetch } from "../league/load";
import { PageHeader } from "../site/PageHeader";
import { SiteFooter } from "../ui/SiteNav";
import { namesFor, namesForTyped, themeNames } from "./ideas";
import { loadKept, toggleKept } from "./kept";
import { Name, NameList, type Shelf } from "./NameList";
import { THEMES } from "./names";
import { chosenHere, loadRoster, type Reading, type Roster } from "./roster";

export const COPIED = "Copied";
export const NOT_COPIED = "Couldn't copy it. Press and hold the name to copy it yourself.";

export interface TeamNamesProps {
  readonly serverUrl?: string;
  readonly storage?: TextStore;
  readonly fetch?: LeagueFetch;
  readonly copy?: (text: string) => Promise<void>;
}

const FIRST_THEME = THEMES[0]?.[0] ?? "";

type View = "mine" | "any" | "themes";

const VIEWS: readonly (readonly [View, string])[] = [
  ["mine", "Your players"],
  ["any", "Any player"],
  ["themes", "Themes"],
];

/** The stars and the copying. Stars are read once the script runs, never into the drawing. */
function useShelf(props: TeamNamesProps): { readonly shelf: Shelf; readonly said: string } {
  const { storage, copy } = props;
  const [kept, setKept] = useState<readonly string[]>([]);
  const [said, setSaid] = useState("");
  useEffect(() => {
    if (storage !== undefined) setKept(loadKept(storage));
  }, [storage]);
  const onKeep = (name: string): void => {
    if (storage !== undefined) setKept(toggleKept(storage, name));
  };
  const onCopy = (name: string): void => {
    setSaid("");
    if (copy === undefined) {
      setSaid(NOT_COPIED);
      return;
    }
    void copy(name).then(
      () => setSaid(`${COPIED}: ${name}`),
      () => setSaid(NOT_COPIED),
    );
  };
  return { shelf: { kept, onKeep, onCopy }, said };
}

function Themes({ shelf }: { readonly shelf: Shelf }): JSX.Element {
  const [theme, setTheme] = useState(FIRST_THEME);
  const [from, setFrom] = useState(0);
  return (
    <>
      <label class="otn-find">
        <span>Theme</span>
        <select
          value={theme}
          onChange={(e) => {
            setTheme(e.currentTarget.value);
            setFrom(0);
          }}
        >
          {THEMES.map(([label]) => (
            <option key={label} value={label}>
              {label}
            </option>
          ))}
        </select>
      </label>
      <NameList names={themeNames(theme)} from={from} onMore={setFrom} shelf={shelf} />
    </>
  );
}

function AnyPlayer({ shelf }: { readonly shelf: Shelf }): JSX.Element {
  const [typed, setTyped] = useState("");
  const [from, setFrom] = useState(0);
  const names = namesForTyped(typed);
  return (
    <>
      <label class="otn-find">
        <span>A player's name</span>
        <input
          type="search"
          autoComplete="off"
          spellcheck={false}
          maxLength={40}
          value={typed}
          onInput={(e) => {
            setTyped(e.currentTarget.value);
            setFrom(0);
          }}
        />
      </label>
      <NameList names={names} from={from} onMore={setFrom} shelf={shelf} />
    </>
  );
}

function Mine(props: {
  readonly reading: Reading;
  readonly shelf: Shelf;
  /** The league has no players yet. */
  readonly onNone: () => void;
}): JSX.Element {
  const { storage } = props.reading;
  const [chosen] = useState(() => chosenHere(storage));
  const [roster, setRoster] = useState<Roster | null>(null);
  const [from, setFrom] = useState(0);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (chosen === null) return;
    let live = true;
    void loadRoster(props.reading, chosen).then((read) => {
      if (!live) return;
      setRoster(read);
      if (read.kind === "none" && read.yet === true) props.onNone();
    });
    return () => {
      live = false;
    };
  }, [chosen, attempt]);
  if (chosen === null) {
    return (
      <p>
        <a class="otn-link" href="../league/">
          Choose your league on the League page
        </a>{" "}
        to get names from your own players, or type a player under Any player.
      </p>
    );
  }
  if (roster === null)
    return (
      <p class="otn-wait" role="status">
        Reading your team…
      </p>
    );
  if (roster.kind === "needs-key") {
    return (
      <p>
        <a class="otn-link" href="../league/">
          Sign in on the League page
        </a>{" "}
        to use your own players.
      </p>
    );
  }
  if (roster.kind === "none" && roster.failed === true) {
    const again = (): void => {
      setRoster(null);
      setAttempt((n) => n + 1);
    };
    return <Problem what="your players" message={roster.message} onRetry={again} />;
  }
  if (roster.kind === "none") return <p role="status">{roster.message}</p>;
  const names = namesFor(roster.players);
  return <NameList names={names} from={from} onMore={setFrom} shelf={props.shelf} />;
}

function Kept({ shelf }: { readonly shelf: Shelf }): JSX.Element | null {
  if (shelf.kept.length === 0) return null;
  return (
    <section class="ots-card otn-card" aria-labelledby="otn-kept">
      <h2 id="otn-kept">Kept on this device</h2>
      {/* all of them: nothing to page through */}
      <ul class="otn-list">
        {shelf.kept.map((name) => (
          <Name key={name} name={name} shelf={shelf} />
        ))}
      </ul>
    </section>
  );
}

function HowToChange(): JSX.Element {
  return (
    <details class="ots-card otn-fold">
      <summary>How to change your team name</summary>
      <h3>Sleeper</h3>
      <p>
        Open your league, go to the Team tab, tap the settings button at the top right, type the
        name and save. Sleeper takes 25 characters.
      </p>
      <h3>ESPN</h3>
      <p>
        Open your team's page, then Team Settings on the website, or Team Info and Edit in the app.
        ESPN splits the name into two boxes of 15 characters each.
      </p>
    </details>
  );
}

function reading(props: TeamNamesProps): Reading | null {
  const { serverUrl, storage, fetch } = props;
  return serverUrl === undefined || storage === undefined || fetch === undefined
    ? null
    : { serverUrl, storage, fetch };
}

export function TeamNamesPage(props: TeamNamesProps): JSX.Element {
  const [view, setView] = useState<View>("themes");
  // Whether the person has tapped a tab: from then on the page leaves the view alone.
  const tapped = useRef(false);
  const { shelf, said } = useShelf(props);
  const own = reading(props);
  // Someone with a league starts on their own players. After the first draw, so the
  // built page and the script's first drawing are the same.
  useEffect(() => {
    if (props.storage !== undefined && chosenHere(props.storage) !== null) setView("mine");
  }, []);
  return (
    <div class="ots-frame">
      <PageHeader
        page={null}
        heading="Fantasy team names"
        help="teamnames"
        line="Made from your own players, any player, or a theme. Tap a name to copy it."
      />
      <div class="ots-page">
        <section class="ots-card otn-card" aria-label="Names">
          <div class="ot-seg" role="group" aria-label="Names from">
            {VIEWS.map(([value, words]) => (
              <button
                key={value}
                type="button"
                aria-pressed={value === view}
                onClick={() => {
                  tapped.current = true;
                  setView(value);
                }}
              >
                {words}
              </button>
            ))}
          </div>
          {view === "themes" && <Themes shelf={shelf} />}
          {view === "any" && <AnyPlayer shelf={shelf} />}
          {view === "mine" && own !== null && (
            <Mine
              reading={own}
              shelf={shelf}
              onNone={() => {
                if (!tapped.current) setView("any");
              }}
            />
          )}
          {view === "mine" && own === null && <p>Choose your league first.</p>}
          <p class="otn-said" role="status">
            {said}
          </p>
        </section>
        <Kept shelf={shelf} />
        <HowToChange />
      </div>
      <SiteFooter from="team-names" />
    </div>
  );
}
