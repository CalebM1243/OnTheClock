/**
 * "Set 3 ESPN lineups" on Your leagues (issue #2011): every move of every league on one list,
 * one yes, then one change for each league with its own result, so one that is refused never
 * stops the others. The first time goes through a league's own page (EspnSet.tsx), where the
 * note is read and the extension is allowed. A script of its own.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, OrderOut } from "../core/api.gen";
import type { SetReply } from "../core/lineup-order";
import {
  endWords,
  loadNotice,
  moveText,
  order,
  orderSteps,
  type OrderStep,
  phoneWords,
  type Server,
} from "./espn-set";
import { awayWords, carryOut, everyText, findWay, type NotSent, type Way } from "./espn-way";
import { planLineup } from "./hand-steps";

export interface LeagueToSet {
  readonly leagueId: string;
  readonly name: string;
  readonly lineup: LineupOut;
}

export interface EspnSetAllProps {
  readonly server: Server;
  readonly phone: boolean;
  readonly leagues: readonly LeagueToSet[];
  /** A league's change is over: read it again. */
  readonly onEnd: (leagueId: string) => void;
}

interface Ready {
  readonly leagueId: string;
  readonly name: string;
  readonly order: OrderOut | null;
  /** What is said of it now: why it can't be set, how it stands, or how it ended. */
  readonly said: string;
}

type View =
  | { readonly at: "start" | "preparing" }
  | { readonly at: "confirm" | "going" | "over"; readonly all: readonly Ready[] };

interface Planned extends LeagueToSet {
  readonly steps: readonly OrderStep[];
}

/** The leagues with moves that can be made from here. */
const planned = (leagues: readonly LeagueToSet[]): readonly Planned[] =>
  leagues.flatMap((league) => {
    const steps = orderSteps(planLineup(league.lineup));
    return steps === null ? [] : [{ ...league, steps }];
  });

/** Null until the note is agreed to and there is an extension that may make the change. A look
 * that got no answer keeps the last one: a phone without a connection must not lose sight of
 * the changes it sent. */
function useWay(server: Server, phone: boolean) {
  const [way, setWay] = useState<Way | null>(null);
  const look = async (): Promise<void> => {
    const notice = await loadNotice(server);
    if (notice === null) return;
    if (notice === "off" || !notice.agreed) {
      setWay(null);
      return;
    }
    const found = await findWay(server, notice, phone);
    if (found === null) {
      setWay((last) => (last?.kind === "phone" ? last : null));
      return;
    }
    const may = found.kind !== "here" || (found.found.signedIn && found.found.allowed);
    setWay(may ? found : null);
  };
  useEffect(() => {
    const back = (): void => {
      if (document.visibilityState === "visible") void look();
    };
    back();
    document.addEventListener("visibilitychange", back);
    return () => document.removeEventListener("visibilitychange", back);
  }, []);
  return { way, look };
}

function resultWords(reply: SetReply | NotSent, way: Way): string {
  if ("problem" in reply) return reply.problem;
  if (reply.state === "done") return "Done. ESPN shows your new lineup.";
  return way.kind === "phone" ? phoneWords(reply) : endWords(reply);
}

const standing = (now: OrderOut): string =>
  now.taken ? "Your computer is changing it…" : "Waiting for your computer…";

function useAll(props: EspnSetAllProps, way: Way | null) {
  const { server } = props;
  const [view, setView] = useState<View>({ at: "start" });
  const running = useRef(false);

  const prepare = async (): Promise<void> => {
    setView({ at: "preparing" });
    const all = await Promise.all(
      planned(props.leagues).map(async ({ leagueId, name, lineup, steps }): Promise<Ready> => {
        const made = await order(server, leagueId, { week: lineup.week, steps });
        return "order" in made
          ? { leagueId, name, order: made.order, said: "" }
          : { leagueId, name, order: null, said: made.problem };
      }),
    );
    setView({ at: all.some((one) => one.order !== null) ? "confirm" : "over", all });
  };

  const go = async (all: readonly Ready[], by: Way): Promise<void> => {
    let now = all;
    const say = (leagueId: string, said: string): void => {
      now = now.map((one) => (one.leagueId === leagueId ? { ...one, said } : one));
      setView({ at: "going", all: now });
    };
    const one = async ({ leagueId, order: made }: Ready): Promise<void> => {
      if (made === null) return;
      say(leagueId, "Setting it on ESPN…");
      const reply = await carryOut(server, by, made, (at) => say(leagueId, standing(at)));
      say(leagueId, resultWords(reply, by));
      if (!("problem" in reply)) props.onEnd(leagueId);
    };
    // The extension here makes one at a time; the server keeps them all for a computer.
    if (by.kind === "phone") await Promise.all(all.map(one));
    else for (const ready of all) await one(ready);
    setView({ at: "over", all: now });
  };
  const alone = (work: () => Promise<void>): void => {
    if (running.current) return;
    running.current = true;
    void work()
      .catch(() => setView({ at: "start" }))
      .finally(() => {
        running.current = false;
      });
  };
  return {
    view,
    start: () => alone(prepare),
    confirm: (all: readonly Ready[]) => way !== null && alone(() => go(all, way)),
    close: () => {
      if (!running.current) setView({ at: "start" });
    },
  };
}

function League(props: { readonly one: Ready; readonly moves: boolean }): JSX.Element {
  const { one } = props;
  return (
    <li>
      <strong>{one.name}</strong>
      {props.moves && one.order !== null && (
        <ul>
          {one.order.moves.map((move) => (
            <li key={move.playerId}>{moveText(move)}</li>
          ))}
        </ul>
      )}
      {one.said !== "" && <p>{one.said}</p>}
    </li>
  );
}

const lineups = (n: number): string => (n === 1 ? "1 ESPN lineup" : `${n} ESPN lineups`);

const TITLES = {
  confirm: (n: number) => `Change ${lineups(n)}?`,
  going: (n: number) => `Setting ${lineups(n)}`,
  over: () => "How it went",
};

function Ask(props: {
  readonly view: Extract<View, { all: unknown }>;
  readonly way: Way;
  readonly onYes: () => void;
  readonly onClose: () => void;
}): JSX.Element {
  const { view, way } = props;
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), [view.at]);
  const n = view.all.filter((one) => one.order !== null).length;
  const phone =
    way.kind === "phone"
      ? ` Your computer makes ${n === 1 ? "it" : "them"}. ${everyText(way.computer)}`
      : "";
  return (
    <section class="ots-card ola-set" aria-labelledby="ola-set-title">
      <h2 id="ola-set-title" ref={title} tabIndex={-1}>
        {TITLES[view.at](n)}
      </h2>
      <ul class="ola-set-list" role={view.at === "confirm" ? undefined : "status"}>
        {view.all.map((one) => (
          <League key={one.leagueId} one={one} moves={view.at === "confirm"} />
        ))}
      </ul>
      {view.at === "confirm" && (
        <p class="ola-set-real">This changes your real teams on ESPN.{phone}</p>
      )}
      {view.at !== "going" && (
        <div class="ola-set-buttons">
          {view.at === "confirm" && (
            <button type="button" class="ot-btn" data-kind="primary" onClick={props.onYes}>
              Yes, change {n === 1 ? "it" : n === 2 ? "both" : `all ${n}`} on ESPN
            </button>
          )}
          <button type="button" class="ot-btn" onClick={props.onClose}>
            {view.at === "confirm" ? "Cancel" : "Close"}
          </button>
        </div>
      )}
    </section>
  );
}

export const SET_ALL_CSS = `
.ots-frame .ola-set h2 { margin: 0 0 var(--ot-space-3); }
.ots-frame .ola-set-list { display: flex; flex-direction: column; gap: var(--ot-space-3); margin: 0; padding: 0; list-style: none; }
.ots-frame .ola-set-list ul { margin: var(--ot-space-1) 0 0; padding-left: 1.2em; }
.ots-frame .ola-set-list p { margin: var(--ot-space-1) 0 0; color: var(--ot-muted); }
.ots-frame .ola-set-real { margin: var(--ot-space-4) 0 0; }
.ola-set-buttons { display: flex; flex-wrap: wrap; gap: var(--ot-space-2); margin-top: var(--ot-space-4); }
.ola-set-start { align-self: flex-start; }
.ots-frame .ola-set-away { margin: 0; color: var(--ot-muted); }
@media (max-width: 480px) { .ola-set-buttons .ot-btn { width: 100%; } }
`;

export function EspnSetAll(props: EspnSetAllProps): JSX.Element | null {
  const { way } = useWay(props.server, props.phone);
  const it = useAll(props, way);
  const { view } = it;
  if (way === null) return null;
  if ("all" in view)
    return <Ask view={view} way={way} onYes={() => it.confirm(view.all)} onClose={it.close} />;
  const n = planned(props.leagues).length;
  // One league is set on its own page, a tap away.
  if (n < 2) return null;
  if (way.kind === "phone" && !way.computer.here)
    return <p class="ola-set-away">{awayWords(way.computer)}</p>;
  return (
    <button
      type="button"
      class="ot-btn ola-set-start"
      data-kind="primary"
      aria-busy={view.at === "preparing"}
      onClick={it.start}
    >
      Set {lineups(n)}
    </button>
  );
}
