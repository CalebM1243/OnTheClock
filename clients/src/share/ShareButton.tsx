/**
 * The Share buttons on the League pages (issue #1179). Only this file is in the page: the
 * sheet, the cards and the drawing are one extra script, fetched at the first press.
 */
import type { FunctionComponent, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { PlayoffOdds, RivalriesOut } from "../core/api.gen";
import type { TextStore } from "../dashboard/remembered";
import { rivals, type VersusRow } from "../league/rivalry";
import { Icon } from "../site/Icon";

interface Sheet {
  readonly onClose: () => void;
}

export function ShareButton<P>(props: {
  readonly load: () => Promise<FunctionComponent<P & Sheet>>;
  readonly sheet: P;
  readonly label?: string;
}): JSX.Element {
  const [open, setOpen] = useState<FunctionComponent<P & Sheet> | null>(null);
  const [failed, setFailed] = useState(false);
  const button = useRef<HTMLButtonElement>(null);
  const wasOpen = useRef(false);
  // Back to the button once the sheet is gone. Safari gives a tapped button no focus, so the
  // sheet can't find it by asking what had the focus.
  useEffect(() => {
    if (wasOpen.current && open === null) button.current?.focus();
    wasOpen.current = open !== null;
  }, [open]);
  const press = (): void => {
    setFailed(false);
    props.load().then(
      (component) => setOpen(() => component),
      () => setFailed(true),
    );
  };
  const Open = open;
  return (
    <>
      <button ref={button} type="button" class="ot-btn ots-cardshare-open" onClick={press}>
        <Icon name="share" />
        {props.label ?? "Share"}
      </button>
      {failed && (
        <p class="otd-problem" role="alert">
          The share card didn't load. Try again.
        </p>
      )}
      {Open !== null && <Open {...props.sheet} onClose={() => setOpen(null)} />}
    </>
  );
}

export function ShareRivalry(props: {
  readonly data: RivalriesOut;
  readonly team: number;
  readonly rows: readonly VersusRow[];
  readonly storage: TextStore;
}): JSX.Element | null {
  if (rivals(props.rows).length === 0) return null;
  return (
    <ShareButton load={() => import("./sheets").then((m) => m.RivalrySheet)} sheet={{ ...props }} />
  );
}

/** Whether there is a chance worth sharing: `team` is still in it and its chance does not
 * round to 0. The same rule as `titleData` (title-card.ts), kept here so the page does
 * not load the cards to decide whether to show the button. */
export function hasChance(odds: PlayoffOdds, team: number): boolean {
  if (odds.bracket) {
    const own = odds.bracket.teams.find((t) => t.team === team);
    if (own === undefined || own.state === "out") return false;
    return own.state === "champion" || Math.round(own.title * 100) > 0;
  }
  const now = odds.teams.find((t) => t.team === team)?.playoffs.at(-1);
  return odds.inSeason && odds.weeks.length > 0 && now !== undefined && Math.round(now * 100) > 0;
}

export function ShareChance(props: {
  readonly odds: PlayoffOdds;
  readonly team: number | null;
}): JSX.Element | null {
  const { odds, team } = props;
  if (team === null || !hasChance(odds, team)) return null;
  return (
    <ShareButton
      load={() => import("./sheets").then((m) => m.ChanceSheet)}
      sheet={{ odds, team }}
    />
  );
}
