/**
 * The league bar above the tabs: the page's name, the league's name and where it is, and
 * "Switch league". The chooser it opens, and the start page's, are in LeagueChooser.tsx, which
 * comes with a script of its own: someone with a league here opens the page without it.
 * League names are other people's text: shown as text only, never as HTML.
 */
import type { ComponentChildren, JSX, RefObject } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { EspnLeagueKept } from "../core/api.gen";
import { IDP_NOTICE } from "../core/idp";
import type { TextStore } from "../dashboard/remembered";
import { Icon } from "../site/Icon";
import { keepEspnLeagues, keptEspnLeague } from "../site/espn-names";
import { shownUser } from "../site/sleeper-id";
import { Back } from "./Back";
import { siteName } from "./choice";
import { loadEspnNames, loadListedEspn } from "./espn-listed";
import type { ChooserProps } from "./LeagueChooser";
import { ESPN_CHOICE_KEY, loadSleeperKind, oldReadText, type LeagueChoice } from "./load";
import { LeagueSheetLater, loadLeagueSheet } from "./more-loader";
import type { TabHistory } from "./tab-history";
import { useTwoColumns } from "./two-columns";

/** The league's own name with its season, or "League 12345 (2026)" while it isn't known. */
export function espnLeagueLabel(league: EspnLeagueKept, name?: string): string {
  // The server keeps the league's own name after the practice copy is gone (#1616).
  return `${name ?? league.name ?? `League ${league.leagueId}`} (${league.season})`;
}

/** The names of the person's ESPN leagues, asked for once there is a league to name (so a
 * page without one asks nothing, and the lineup is never kept waiting). */
export function useEspnNames(
  props: Pick<ChooserProps, "serverUrl" | "fetch" | "token" | "storage">,
  wanted: boolean,
): ReadonlyMap<string, string> {
  const { serverUrl, fetch, token, storage } = props;
  const [names, setNames] = useState<ReadonlyMap<string, string>>(new Map());
  useEffect(() => {
    if (!wanted) return undefined;
    let live = true;
    void loadEspnNames(fetch, serverUrl, token).then((found) => {
      if (!live) return;
      keepEspnLeagues(
        storage,
        Array.from(found, ([id, name]) => ({ id, name })),
      );
      setNames(found);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, wanted]);
  return names;
}

/** A quiet line for an ESPN read more than a week old (kept for weeks before a draft). */
export function OldRead(props: {
  readonly readAt: string;
  readonly now?: (() => number) | undefined;
  /** The season of a finished league: there is nothing left to read of it. */
  readonly ended?: number | undefined;
}): JSX.Element | null {
  const text = oldReadText(props.readAt, (props.now ?? Date.now)(), props.ended);
  return text === "" ? null : <span class="otl-old-read">{text}</span>;
}

/** A league's name for the bar, and the quiet line beside it. */
type BarWords = readonly [title: string, where: string];

function sleeperWords(choice: LeagueChoice | null, storage: ChooserProps["storage"]): BarWords {
  const username = shownUser(storage, choice?.username ?? "");
  const where = username === "" ? "Sleeper" : `Sleeper · ${username}`;
  return [choice?.name ?? "Your Sleeper league", where];
}

/** Where the server no longer has the league, what this browser last knew of it (#1455). */
function espnWords(
  espn: EspnLeagueKept | null,
  names: ReadonlyMap<string, string>,
  storage: TextStore,
): BarWords {
  const kept = keptEspnLeague(storage, espn?.leagueId ?? storage.getItem(ESPN_CHOICE_KEY));
  if (espn === null) {
    const where = kept?.season === undefined ? "ESPN" : `ESPN · ${kept.season}`;
    return [kept?.name ?? "Your ESPN league", where];
  }
  const name = names.get(espn.leagueId) ?? kept?.name ?? espnLeagueLabel(espn);
  return [name, `ESPN · ${espn.season}`];
}

/** How many defender spots the chosen Sleeper league starts (0 for any other, and while
 * the server hasn't said). */
function useDefenders(props: ChooserProps): number {
  const { serverUrl, fetch, token, platform } = props;
  const leagueId = platform === "sleeper" ? props.choice?.leagueId : undefined;
  const [found, setFound] = useState({ leagueId, spots: 0 });
  useEffect(() => {
    if (leagueId === undefined) return undefined;
    let live = true;
    void loadSleeperKind(fetch, serverUrl, token, leagueId).then((kind) => {
      if (live) setFound({ leagueId, spots: kind?.defenders ?? 0 });
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, leagueId]);
  return found.leagueId === leagueId ? found.spots : 0;
}

/** The two buttons that open the leagues: a phone shows one and a computer the other.
 * Closing puts the focus back where it was opened from; the hidden one doesn't take it. */
function useOpeners(open: boolean): {
  readonly button: RefObject<HTMLButtonElement | null>;
  readonly headpick: RefObject<HTMLButtonElement | null>;
} {
  const button = useRef<HTMLButtonElement>(null);
  const headpick = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  useEffect(() => {
    if (wasOpen.current && !open) {
      headpick.current?.focus();
      button.current?.focus();
    }
    wasOpen.current = open;
  }, [open]);
  return { button, headpick };
}

const WARM_MS = 1500;

/** The list's own script comes a moment after the page, so the first tap finds it here. */
function useWarmList(): void {
  useEffect(() => {
    const timer = setTimeout(() => void loadLeagueSheet().catch(() => undefined), WARM_MS);
    return () => clearTimeout(timer);
  }, []);
}

/** The chosen ESPN league as the server keeps it, or null while it is read (and on Sleeper). */
function useEspnLeague(props: ChooserProps & { readonly epoch: number }): EspnLeagueKept | null {
  const { serverUrl, fetch, token, storage, platform } = props;
  const [espn, setEspn] = useState<EspnLeagueKept | null>(null);
  useEffect(() => {
    if (platform !== "espn") return undefined;
    let live = true;
    // Another league was chosen: the one before is not named while this one is read.
    setEspn((was) => (was?.leagueId === storage.getItem(ESPN_CHOICE_KEY) ? was : null));
    const chosen = storage.getItem(ESPN_CHOICE_KEY);
    void loadListedEspn(fetch, serverUrl, token, { shown: chosen, quick: true }).then((result) => {
      if (!live || result.kind !== "ok") return;
      const kept = storage.getItem(ESPN_CHOICE_KEY);
      setEspn(result.leagues.find((l) => l.leagueId === kept) ?? result.leagues[0] ?? null);
    });
    return () => {
      live = false;
    };
  }, [fetch, serverUrl, token, storage, platform, props.epoch]);
  return espn;
}

/** A computer keeps the way to all leagues beside "Switch league", so the page's name stands
 * at the same height whether there is one or not. Above the bar and beside the button. */
function useWayToAll(onBack: (() => void) | undefined) {
  const wide = useTwoColumns();
  const back = onBack !== undefined && <Back to="All leagues" onBack={onBack} />;
  return wide ? [false, back] : [back, false];
}

/** The top of every League page: the page's name, which league is being read, and a way
 * to switch. */
export function LeagueBar(
  props: ChooserProps & {
    readonly open: boolean;
    readonly onOpen: (open: boolean) => void;
    /** Changes when the league does (ESPN's choice is in `storage`, not in props). */
    readonly epoch: number;
    /** Opens the page of all leagues; absent for someone in one. */
    readonly onAll?: (() => void) | undefined;
    /** The same, for the line above the tabs: only where it can't push them down. */
    readonly onBack?: (() => void) | undefined;
    /** Lets the phone's Back button close the list. */
    readonly tabHistory?: TabHistory | undefined;
    /** The page's name. */
    readonly children: ComponentChildren;
  },
): JSX.Element {
  const { platform } = props;
  const espn = useEspnLeague(props);
  const names = useEspnNames(props, platform === "espn" && espn !== null);
  const { button, headpick } = useOpeners(props.open);
  useWarmList();
  const defenders = useDefenders(props);
  const [backAbove, backBeside] = useWayToAll(props.onBack);
  const sleeper = platform === "sleeper";
  const [title, where] =
    platform === "espn"
      ? espnWords(espn, names, props.storage)
      : sleeper
        ? sleeperWords(props.choice, props.storage)
        : [props.choice?.name ?? "Your league", siteName(platform)];
  return (
    <section class="otl-bar" aria-label="League">
      {backAbove}
      {/* On a phone: the league's name in the header, in place of the row below. */}
      <button
        ref={headpick}
        type="button"
        class="otl-headpick"
        aria-expanded={props.open}
        aria-controls="otl-chooser"
        aria-label={`${title}. Choose another league`}
        onClick={() => props.onOpen(!props.open)}
      >
        <span data-name={title} />
        <Icon name="chevron-right" size={16} />
      </button>
      <div class="otl-bar-line">
        <div class="otl-bar-text">
          {props.children}
          {/* An ESPN league's name and season take two lines: room for them while they load. */}
          <p style={platform === "espn" && espn === null ? { minHeight: "2lh" } : undefined}>
            <strong>{title}</strong> <span>{where}</span>
          </p>
          {espn !== null && platform === "espn" && (
            <OldRead
              readAt={espn.readAt}
              now={props.now}
              ended={espn.seasonOver ? espn.season : undefined}
            />
          )}
        </div>
        <button
          ref={button}
          type="button"
          class="ot-btn"
          data-switch-league
          aria-expanded={props.open}
          aria-controls="otl-chooser"
          onClick={() => props.onOpen(!props.open)}
        >
          Switch league
        </button>
        {backBeside}
      </div>
      {defenders > 0 && (
        <p class="otl-bar-note" role="note">
          {IDP_NOTICE}
        </p>
      )}
      {props.open && (
        <LeagueSheetLater {...props} button={button.current} onClose={() => props.onOpen(false)} />
      )}
    </section>
  );
}
