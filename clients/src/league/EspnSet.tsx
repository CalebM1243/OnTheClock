/**
 * "Set my lineup on ESPN" in the sheet of moves (issue #2010): the words to agree to the
 * first time, a list of every move to confirm, how it went, and Undo. The person's browser
 * extension makes the change; without one, or with the switch off, nothing of this shows and
 * the sheet is as it always was. On a phone the person's computer makes it (espn-way.ts,
 * issue #2011). A script of its own (HandOff.tsx).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, NoticeOut, OrderOut } from "../core/api.gen";
import {
  agree,
  askToAllow,
  endWords,
  loadNotice,
  moveText,
  NOT_ORDERED,
  order,
  orderSteps,
  OTHER_ACCOUNT,
  type Server,
  phoneWords,
  SWITCHED_OFF,
} from "./espn-set";
import { awayWords, carryOut, everyText, findWay, leftText, takeBack, type Way } from "./espn-way";
import { planLineup } from "./hand-steps";

export interface EspnSetProps {
  readonly server: Server;
  readonly leagueId: string;
  /** The lineup with the moves still to do. */
  readonly todo: LineupOut;
  /** It may be ordered from a phone (the switch). */
  readonly phone: boolean;
  /** The button is there: "Open ESPN" is no longer the main one. */
  readonly onOffer: (offered: boolean) => void;
  /** Reads the lineup again, once ESPN has the change. */
  readonly check: () => Promise<unknown>;
}

type View =
  | { readonly at: "start"; readonly said?: string }
  | { readonly at: "agree" }
  | { readonly at: "allow" }
  | { readonly at: "confirm"; readonly order: OrderOut }
  | { readonly at: "busy"; readonly said: string }
  /** Sent from a phone: `now` is how it stands on the server. */
  | { readonly at: "waiting"; readonly now: OrderOut }
  | { readonly at: "done"; readonly order: OrderOut };

interface Ready {
  readonly notice: NoticeOut;
  readonly way: Way;
}

/** The words and the extension: null until both are known to be there. Looked for again on
 * coming back to the page, since the person may have allowed it in the extension. */
function useReady(server: Server, phone: boolean) {
  const [ready, setReady] = useState<Ready | null>(null);
  const latest = useRef<Ready | null>(null);
  latest.current = ready;
  const again = useRef(() => {});
  useEffect(() => {
    let live = true;
    const look = async (known: NoticeOut | undefined): Promise<void> => {
      const notice = known ?? (await loadNotice(server));
      if (notice === null || notice === "off") return;
      const way = await findWay(server, notice, phone);
      if (live && way !== null) setReady((was) => ({ notice: was?.notice ?? notice, way }));
    };
    const back = (): void => {
      if (document.visibilityState === "visible") void look(latest.current?.notice);
    };
    again.current = back;
    void look(undefined);
    document.addEventListener("visibilitychange", back);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", back);
    };
  }, []);
  return { ready, setReady, look: () => again.current() };
}

/** Everything the buttons do. One thing at a time: a second tap while one runs does nothing. */
function useSetting(props: EspnSetProps) {
  const { server, leagueId, todo } = props;
  const { ready, setReady, look } = useReady(server, props.phone);
  const [view, setView] = useState<View>({ at: "start" });
  const running = useRef(false);
  const alone = (work: () => Promise<View>): void => {
    if (running.current) return;
    running.current = true;
    void work()
      .catch((): View => ({ at: "start", said: NOT_ORDERED }))
      .then((next) => {
        running.current = false;
        setView(next);
      });
  };
  const steps = orderSteps(planLineup(todo));

  /** The server said no: the switch or the words may have changed since the page asked. */
  const askAgain = async (now: Ready, said: string): Promise<View> => {
    const notice = await loadNotice(server);
    if (notice === "off") {
      setReady(null);
      return { at: "start", said: SWITCHED_OFF };
    }
    if (notice === null) return { at: "start", said: NOT_ORDERED };
    setReady({ ...now, notice });
    return notice.agreed ? { at: "start", said } : { at: "agree" };
  };
  const prepare = async (what: Parameters<typeof order>[2]): Promise<View> => {
    setView({ at: "busy", said: "Getting the moves ready…" });
    const made = await order(server, leagueId, what);
    if ("order" in made) return { at: "confirm", order: made.order };
    return made.no && ready !== null
      ? askAgain(ready, made.problem)
      : { at: "start", said: made.problem };
  };
  const begin = async (now: Ready): Promise<View> => {
    const { way } = now;
    if (way.kind === "here" && !way.found.signedIn)
      return { at: "start", said: endWords({ state: "signed-out" }) };
    if (!now.notice.agreed) return { at: "agree" };
    if (way.kind === "here" && !way.found.allowed) return { at: "allow" };
    if (isAway(now)) return { at: "start" };
    return steps === null ? { at: "start" } : prepare({ week: todo.week, steps });
  };
  return {
    ready,
    view,
    look,
    offered: ready !== null && (steps !== null || view.at !== "start"),
    start: () => ready !== null && alone(() => begin(ready)),
    cancel: () => {
      if (!running.current) setView({ at: "start" });
    },
    agreed: () =>
      ready !== null &&
      alone(async () => {
        const notice = await agree(server, ready.notice.version);
        if (notice?.agreed !== true) return askAgain(ready, NOT_ORDERED);
        const now = { ...ready, notice };
        setReady(now);
        return begin(now);
      }),
    allow: () => ready?.way.kind === "here" && void askToAllow(ready.way.found.id),
    takeBack: (sent: OrderOut) => void takeBack(server, sent),
    undo: (made: OrderOut) => alone(() => prepare({ week: made.week, undo: made.id })),
    confirm: (made: OrderOut) =>
      ready !== null &&
      alone(async () => {
        setView({ at: "busy", said: "Setting your lineup on ESPN…" });
        const { way } = ready;
        const reply = await carryOut(server, way, made, (now) => setView({ at: "waiting", now }));
        if ("problem" in reply) return { at: "start", said: reply.problem };
        void props.check();
        if (reply.state === "done") return { at: "done", order: made };
        if (way.kind === "phone") return { at: "start", said: phoneWords(reply) };
        return reply.state === "refused" && reply.reason === "off"
          ? askAgain(ready, OTHER_ACCOUNT)
          : { at: "start", said: endWords(reply) };
      }),
  };
}

type Setting = ReturnType<typeof useSetting>;

/** The change would wait for a computer that is off or asleep. Known only once the note is
 * agreed to: until then the first tap is for reading it. */
const isAway = ({ way, notice }: Ready): boolean =>
  way.kind === "phone" && notice.agreed && !way.computer.here;

function Choice(props: {
  readonly yes: string;
  readonly onYes: () => void;
  readonly no: string;
  readonly onNo: () => void;
}): JSX.Element {
  return (
    <div class="otl-hand-buttons">
      <button type="button" class="ot-btn" data-kind="primary" onClick={props.onYes}>
        {props.yes}
      </button>
      <button type="button" class="ot-btn" onClick={props.onNo}>
        {props.no}
      </button>
    </div>
  );
}

/** A question in the sheet. The focus goes to it: the button that asked is gone. */
function Ask(props: { readonly title: string; readonly children: ComponentChildren }): JSX.Element {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), []);
  return (
    <section class="otl-set-ask" aria-labelledby="otl-set-title">
      <h3 id="otl-set-title" ref={title} tabIndex={-1}>
        {props.title}
      </h3>
      {props.children}
    </section>
  );
}

function AgreeFirst(props: { readonly it: Setting; readonly text: string }): JSX.Element {
  const { it, text } = props;
  return (
    <Ask title="Before the first time">
      {text.split(/\n\s*\n/).map((part) => (
        <p key={part}>{part}</p>
      ))}
      <Choice yes="I agree" onYes={it.agreed} no="Not now" onNo={it.cancel} />
    </Ask>
  );
}

function AllowFirst(props: { readonly it: Setting }): JSX.Element {
  const { it } = props;
  const allowed = it.ready?.way.kind === "here" && it.ready.way.found.allowed;
  return (
    <Ask title="Let the extension do it">
      <p>
        {allowed
          ? "The extension may set your lineup now."
          : "The extension opens. Tick the box there and say yes to Chrome, then come back here."}
      </p>
      <Choice
        yes={allowed ? "Go on" : "Open the extension"}
        onYes={allowed ? it.start : it.allow}
        no="Not now"
        onNo={it.cancel}
      />
    </Ask>
  );
}

function Confirm(props: { readonly it: Setting; readonly order: OrderOut }): JSX.Element {
  const { it, order: made } = props;
  const back = made.undoes !== null;
  return (
    <Ask title={back ? "Put your ESPN lineup back?" : "Change your ESPN lineup?"}>
      <ul class="otl-set-moves">
        {made.moves.map((move) => (
          <li key={move.playerId}>{moveText(move)}</li>
        ))}
      </ul>
      <p>
        This changes your real team on ESPN.
        {it.ready?.way.kind === "phone" &&
          ` Your computer makes the change. ${everyText(it.ready.way.computer)}`}
      </p>
      <Choice
        yes={back ? "Yes, put it back" : "Yes, change it on ESPN"}
        onYes={() => it.confirm(made)}
        no="Cancel"
        onNo={it.cancel}
      />
    </Ask>
  );
}

/** What the status line says: how it went, or what is under way. */
function saidOf(view: View): string {
  if (view.at === "done")
    return view.order.undoes === null
      ? "Done. ESPN shows your new lineup."
      : "Done. ESPN shows your old lineup.";
  if (view.at === "waiting")
    return view.now.taken
      ? "Your computer is changing your lineup on ESPN…"
      : "Waiting for your computer…";
  return view.at === "busy" || view.at === "start" ? (view.said ?? "") : "";
}

/** Until a computer comes for it: how long that may take, and the way back. */
function Waiting(props: { readonly it: Setting; readonly now: OrderOut }): JSX.Element | null {
  const { it, now } = props;
  if (now.taken) return null;
  return (
    <>
      <p class="otl-set-note">{leftText(now.secondsLeft)}</p>
      <button type="button" class="ot-btn" onClick={() => it.takeBack(now)}>
        Take it back
      </button>
    </>
  );
}

/** Said before the tap, with "Open ESPN" left as the main button. */
function Away(props: { readonly it: Setting; readonly way: Way }): JSX.Element {
  return (
    <>
      <p class="otl-set-note">{props.way.kind === "phone" && awayWords(props.way.computer)}</p>
      <button type="button" class="ot-btn" onClick={props.it.look}>
        Look again
      </button>
    </>
  );
}

function Now(props: { readonly it: Setting; readonly notice: NoticeOut }): JSX.Element | null {
  const { it, notice } = props;
  const { view } = it;
  if (view.at === "agree") return <AgreeFirst it={it} text={notice.text} />;
  if (view.at === "allow") return <AllowFirst it={it} />;
  if (view.at === "confirm") return <Confirm key={view.order.id} it={it} order={view.order} />;
  if (view.at === "busy") return null;
  if (view.at === "waiting") return <Waiting it={it} now={view.now} />;
  if (view.at === "done") {
    const made = view.order;
    return made.undoes === null ? (
      <button type="button" class="ot-btn" onClick={() => it.undo(made)}>
        Undo
      </button>
    ) : null;
  }
  if (it.ready !== null && isAway(it.ready)) return <Away it={it} way={it.ready.way} />;
  return (
    <button type="button" class="ot-btn" data-kind="primary" onClick={it.start}>
      Set my lineup on ESPN
    </button>
  );
}

export function EspnSet(props: EspnSetProps): JSX.Element {
  const it = useSetting(props);
  const { offered } = it;
  const said = useRef<HTMLParagraphElement>(null);
  const words = saidOf(it.view);
  const main = offered && (it.view.at !== "start" || it.ready === null || !isAway(it.ready));
  useEffect(() => props.onOffer(main), [main]);
  // The button that had the focus is gone: it goes to what is said instead.
  useEffect(() => {
    if (words !== "") said.current?.focus();
  }, [words]);
  return (
    <div class="otl-set">
      <p ref={said} class="otl-hand-words" role="status" tabIndex={-1}>
        {words}
      </p>
      {offered && it.ready !== null && <Now it={it} notice={it.ready.notice} />}
    </div>
  );
}
