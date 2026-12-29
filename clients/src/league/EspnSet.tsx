/**
 * "Set my lineup on ESPN" in the sheet of moves (issue #2010): the words to agree to the
 * first time, a list of every move to confirm, how it went, and Undo. The person's browser
 * extension makes the change; without one, or with the switch off, nothing of this shows and
 * the sheet is as it always was. A script of its own (HandOff.tsx).
 */
import type { ComponentChildren, JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { LineupOut, NoticeOut, OrderOut } from "../core/api.gen";
import {
  agree,
  askToAllow,
  endWords,
  findExtension,
  type Found,
  loadNotice,
  moveText,
  NOT_ORDERED,
  order,
  orderSteps,
  OTHER_ACCOUNT,
  type Server,
  setOnEspn,
  SWITCHED_OFF,
} from "./espn-set";
import { planLineup } from "./hand-steps";

export interface EspnSetProps {
  readonly server: Server;
  readonly leagueId: string;
  /** The lineup with the moves still to do. */
  readonly todo: LineupOut;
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
  | { readonly at: "done"; readonly order: OrderOut };

interface Ready {
  readonly notice: NoticeOut;
  readonly found: Found;
}

/** The words and the extension: null until both are known to be there. Looked for again on
 * coming back to the page, since the person may have allowed it in the extension. */
function useReady(server: Server) {
  const [ready, setReady] = useState<Ready | null>(null);
  const latest = useRef<Ready | null>(null);
  latest.current = ready;
  useEffect(() => {
    let live = true;
    const look = async (known: NoticeOut | undefined): Promise<void> => {
      const notice = known ?? (await loadNotice(server));
      if (notice === null || notice === "off") return;
      const found = await findExtension(notice.extensions);
      if (live && found !== null) {
        setReady((was) => ({ notice: was?.notice ?? notice, found }));
      }
    };
    const back = (): void => {
      if (document.visibilityState === "visible") void look(latest.current?.notice);
    };
    void look(undefined);
    document.addEventListener("visibilitychange", back);
    return () => {
      live = false;
      document.removeEventListener("visibilitychange", back);
    };
  }, []);
  return { ready, setReady };
}

/** Everything the buttons do. One thing at a time: a second tap while one runs does nothing. */
function useSetting(props: EspnSetProps) {
  const { server, leagueId, todo } = props;
  const { ready, setReady } = useReady(server);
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
    if (!now.found.signedIn) return { at: "start", said: endWords({ state: "signed-out" }) };
    if (!now.notice.agreed) return { at: "agree" };
    if (!now.found.allowed) return { at: "allow" };
    return steps === null ? { at: "start" } : prepare({ week: todo.week, steps });
  };
  return {
    ready,
    view,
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
    allow: () => ready !== null && void askToAllow(ready.found.id),
    undo: (made: OrderOut) => alone(() => prepare({ week: made.week, undo: made.id })),
    confirm: (made: OrderOut) =>
      ready !== null &&
      alone(async () => {
        setView({ at: "busy", said: "Setting your lineup on ESPN…" });
        const reply = await setOnEspn(server, ready.found.id, made);
        void props.check();
        if (reply.state === "done") return { at: "done", order: made };
        return reply.state === "refused" && reply.reason === "off"
          ? askAgain(ready, OTHER_ACCOUNT)
          : { at: "start", said: endWords(reply) };
      }),
  };
}

type Setting = ReturnType<typeof useSetting>;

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
  const allowed = it.ready?.found.allowed === true;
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
      <p>This changes your real team on ESPN.</p>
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
  return view.at === "busy" || view.at === "start" ? (view.said ?? "") : "";
}

function Now(props: { readonly it: Setting; readonly notice: NoticeOut }): JSX.Element | null {
  const { it, notice } = props;
  const { view } = it;
  if (view.at === "agree") return <AgreeFirst it={it} text={notice.text} />;
  if (view.at === "allow") return <AllowFirst it={it} />;
  if (view.at === "confirm") return <Confirm key={view.order.id} it={it} order={view.order} />;
  if (view.at === "busy") return null;
  if (view.at === "done") {
    const made = view.order;
    return made.undoes === null ? (
      <button type="button" class="ot-btn" onClick={() => it.undo(made)}>
        Undo
      </button>
    ) : null;
  }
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
  useEffect(() => props.onOffer(offered), [offered]);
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
