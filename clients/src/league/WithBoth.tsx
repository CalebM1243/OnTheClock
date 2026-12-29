/** A tab with both lineups open over it, or not. The tab stays where it is, only hidden, so
 * Back finds it as it was left: the same place on the page, nothing read again. */
import type { ComponentChildren, JSX } from "preact";
import { useContext, useEffect, useLayoutEffect, useRef, useState } from "preact/hooks";

import type { LineupOut } from "../core/api.gen";
import { Back } from "./Back";
import { BOTH_LABEL, BothContext, hasBoth } from "./both";
import { rivalGame } from "./both-games";
import type { LeagueFetch, Platform } from "./load";
import type { LiveRead } from "./keep-current";
import { Loading } from "./Loading";
import type { VersusProps } from "./Versus";
import { DefensesFor } from "./Meets";

export interface WithBothProps {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly platform: Platform;
  readonly leagueId: string;
  readonly username: string | null;
  /** The tab's own answer; `null` until it is in. */
  readonly lineup: LineupOut | null;
  /** The tab's read of it. While the answer is the last visit's (`kept`), the lineups wait
   * for the new one, or say that it was lost: the tab's own word on that is hidden here. */
  readonly read: Pick<LiveRead<unknown>, "kept" | "failed" | "checking" | "why" | "refresh">;
  /** A spot nobody on the bench fits has a pickup listed, as the tab's own card says. */
  readonly pickup: boolean;
  /** The name of the tab, for the way back. */
  readonly tab: string;
  readonly onOpenTab?: ((id: string) => void) | undefined;
  readonly children: ComponentChildren;
}

type Page = typeof import("./Versus");

/** Where the page was scrolled to when `shown` began, put back when it ends, with focus on
 * the button that opened it (`from`: the team of the score that did, "" for the card). */
function useSamePlace(
  shown: boolean,
  from: string,
  under: { readonly current: HTMLElement | null },
): void {
  const was = useRef({ shown, top: 0, from });
  // Read as the tab is hidden, before the shorter page can move it.
  if (shown && !was.current.shown) was.current = { shown, top: globalThis.scrollY ?? 0, from };
  useLayoutEffect(() => {
    if (shown || !was.current.shown) return;
    const { top, from: opener } = was.current;
    was.current = { shown, top: 0, from: "" };
    globalThis.scrollTo?.(0, top);
    under.current
      ?.querySelector<HTMLElement>(`[data-both-lineups="${opener}"]`)
      ?.focus({ preventScroll: true });
  }, [shown]);
}

/** The page's script, fetched the first time it is opened. */
function VersusLater(props: VersusProps): JSX.Element {
  const [code, setCode] = useState<Page | null>(null);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let live = true;
    import("./Versus").then(
      (page) => live && setCode(page),
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, []);
  if (failed)
    return (
      <>
        <Back to={props.tab} title={BOTH_LABEL} onBack={props.onBack} />
        <p class="otd-problem" role="alert">
          Couldn't load both lineups. Reload and try again.
        </p>
      </>
    );
  return code === null ? (
    <Loading shape="rows">Reading both lineups…</Loading>
  ) : (
    <code.Versus {...props} />
  );
}

export function WithBoth(props: WithBothProps): JSX.Element {
  const { lineup, children } = props;
  const both = useContext(BothContext);
  const under = useRef<HTMLDivElement>(null);
  const none = lineup !== null && !hasBoth(lineup);
  const wanted = both?.shown === true;
  // Another team's game, while the league's scores still list it.
  const team = lineup === null ? null : (rivalGame(lineup, both?.team ?? null)?.team ?? null);
  const nothing = none && team === null;
  // Until the tab's answer is in, the tab itself says so (or why there is none).
  const shown = wanted && lineup !== null && !nothing;
  useSamePlace(shown, team ?? "", under);
  useEffect(() => {
    if (wanted && nothing) both.gone(); // the opponent is gone since: nothing to show
  }, [wanted, nothing]);
  const { serverUrl, fetch, token, platform, leagueId, onOpenTab } = props;
  return (
    <DefensesFor
      league={{ serverUrl, fetch, token, platform, leagueId }}
      week={lineup?.week ?? 0}
      onOpenTab={onOpenTab}
    >
      <div ref={under} class="otl-under" hidden={shown}>
        {children}
      </div>
      {shown && (
        <VersusLater
          {...props}
          lineup={lineup}
          team={team}
          onStep={both.pick}
          onBack={both.close}
        />
      )}
    </DefensesFor>
  );
}
