/**
 * The page /app/problem/ (issue #1162): "Report a problem". One form, reached from the
 * footer of every page, the draft panel and the extension's settings.
 *
 * What is sent is one object (`buildReport`) and the list "Sent with your report" is
 * drawn from that same object, so the two can't differ. Nothing about the page the
 * person came from is read but the name in `?from=` (a fixed list, `site/problem-from`):
 * no address, no `#` part, no screenshot. The text is not saved in the browser.
 */
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from "preact/hooks";
import type { JSX } from "preact";

import type { MyReport, ProblemsAbout } from "../core/api.gen";
import { loadRemembered, type TextStore } from "../dashboard/remembered";
import { PageHeader } from "../site/PageHeader";
import { backPath, clientFacts, problemFrom } from "../site/problem-from";
import { SiteFooter } from "../ui/SiteNav";
import {
  buildReport,
  KINDS,
  loadAbout,
  loadMine,
  loadWho,
  MAX_TEXT,
  sendReport,
  sentRows,
  shortDay,
  type Context,
  type Draft,
  type Kind,
  type ProblemFetch,
  type Who,
} from "./load";

export interface ProblemProps {
  readonly serverUrl: string;
  readonly storage: TextStore;
  readonly fetch: ProblemFetch;
  /** The page's own query (`?from=league-waivers&ext=0.1.2`). */
  readonly search: string;
  readonly userAgent: string;
}

type Phase =
  | { readonly kind: "writing" }
  | { readonly kind: "sending" }
  | { readonly kind: "sent" }
  | { readonly kind: "failed"; readonly message: string };

const NO_ONE: Who = { account: false, email: false, useKey: false };

/** The window's size, kept current so the list always shows what would be sent. */
function useWindowSize(): { width: number; height: number } {
  const read = (): { width: number; height: number } => ({
    width: Math.round(window.innerWidth),
    height: Math.round(window.innerHeight),
  });
  const [size, setSize] = useState(read);
  useEffect(() => {
    const onResize = (): void => setSize(read());
    window.addEventListener("resize", onResize);
    return () => window.removeEventListener("resize", onResize);
  }, []);
  return size;
}

function KindChoice(props: {
  readonly kind: Kind;
  readonly onChoose: (kind: Kind) => void;
}): JSX.Element {
  return (
    <fieldset class="otp-kind">
      <legend>What is it?</legend>
      <div class="ot-seg">
        {KINDS.map((item) => (
          <button
            key={item.id}
            type="button"
            data-wrap="true"
            aria-pressed={item.id === props.kind}
            onClick={() => props.onChoose(item.id)}
          >
            {item.label}
          </button>
        ))}
      </div>
    </fieldset>
  );
}

function SentList(props: { readonly rows: ReturnType<typeof sentRows> }): JSX.Element {
  return (
    <section class="otp-sent" aria-labelledby="otp-sent-title">
      <h2 id="otp-sent-title">Sent with your report</h2>
      <dl class="otp-facts" data-testid="sent-list">
        {props.rows.map((row) => (
          <>
            <dt>{row.label}</dt>
            <dd>{row.value}</dd>
          </>
        ))}
      </dl>
      <p class="ots-meaning">
        No screenshot is taken: it could show other people's names. The page's address is not sent
        either.
      </p>
    </section>
  );
}

/** What the server says: whether it takes reports and its version, and who is signed in. */
function useServer(
  props: ProblemProps,
  token: string,
): { about: ProblemsAbout | null | undefined; who: Who } {
  const [about, setAbout] = useState<ProblemsAbout | null | undefined>(undefined);
  const [who, setWho] = useState<Who>(NO_ONE);
  useEffect(() => {
    let live = true;
    void loadAbout(props.fetch, props.serverUrl).then((found) => {
      if (live) setAbout(found);
    });
    void loadWho(props.fetch, props.serverUrl, token).then((found) => {
      if (live) setWho(found);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, token]);
  return { about, who };
}

/** The person's own reports, read once it is known they are signed in (after the form is
 * already up), and again after one is sent. */
function useMine(props: ProblemProps, who: Who, token: string, sent: boolean): readonly MyReport[] {
  const [mine, setMine] = useState<readonly MyReport[]>([]);
  // Another sign-in or key: the list on screen is no longer theirs. (A sent report keeps
  // it, so it doesn't blink.)
  useEffect(() => setMine([]), [who, token]);
  useEffect(() => {
    if (!who.account) return undefined;
    let live = true;
    void loadMine(props.fetch, props.serverUrl, who.useKey ? token : null).then((found) => {
      if (live) setMine(found);
    });
    return () => {
      live = false;
    };
  }, [props.fetch, props.serverUrl, who, token, sent]);
  return mine;
}

function YourReports(props: { readonly reports: readonly MyReport[] }): JSX.Element {
  return (
    <section class="ots-card" aria-labelledby="otp-mine-title">
      <h2 id="otp-mine-title">Your reports</h2>
      <ul class="otp-mine">
        {props.reports.map((report) => (
          <li>
            <p class="otp-mine-state">
              <span>{shortDay(report.at)}</span>
              <span data-done={report.handledAt !== null}>
                {report.handledAt === null ? "Sent" : `Done on ${shortDay(report.handledAt)}`}
              </span>
            </p>
            <p class="otp-mine-text">{report.text}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The extension's version from `?ext=`, if it looks like one. */
function extensionOf(query: URLSearchParams): string {
  const found = query.get("ext") ?? "";
  return /^[0-9A-Za-z.]{1,16}$/.test(found) ? found : "";
}

interface FormProps {
  readonly draft: Draft;
  readonly onDraft: (draft: Draft) => void;
  readonly canEmail: boolean;
  readonly rows: ReturnType<typeof sentRows>;
  readonly phase: Phase;
  readonly canSend: boolean;
  readonly onSubmit: (event: Event) => void;
}

function ProblemForm(props: FormProps): JSX.Element {
  const { draft, onDraft, phase } = props;
  return (
    <form class="otp-form" onSubmit={props.onSubmit}>
      <KindChoice kind={draft.kind} onChoose={(kind) => onDraft({ ...draft, kind })} />
      <label>
        What happened?
        <textarea
          class="otp-text"
          name="text"
          maxLength={MAX_TEXT}
          value={draft.text}
          aria-describedby="otp-names otp-count"
          onInput={(event) =>
            onDraft({ ...draft, text: (event.target as HTMLTextAreaElement).value })
          }
        />
      </label>
      <p class="otp-hint">
        <span id="otp-names">Leave out other people's names.</span>
        <span id="otp-count" class="otp-count">
          {draft.text.length.toLocaleString("en-US")} / {MAX_TEXT.toLocaleString("en-US")}
        </span>
      </p>
      {props.canEmail && (
        <label class="otp-tick">
          <input
            type="checkbox"
            checked={draft.mayEmail}
            onChange={(event) =>
              onDraft({ ...draft, mayEmail: (event.target as HTMLInputElement).checked })
            }
          />
          <span>You may email me about this, at the address I sign in with</span>
        </label>
      )}
      <SentList rows={props.rows} />
      {phase.kind === "failed" && (
        <p class="otp-problem" role="alert">
          {phase.message}
        </p>
      )}
      <p class="otp-actions">
        {/* While it sends it stays a stop for the keyboard, which would lose its place. */}
        <button
          type="submit"
          class="ot-btn"
          data-kind="primary"
          disabled={!props.canSend && phase.kind !== "sending"}
          aria-disabled={phase.kind === "sending"}
        >
          {phase.kind === "sending" ? "Sending…" : "Send report"}
        </button>
      </p>
    </form>
  );
}

function Thanks(props: {
  readonly sent: boolean;
  readonly signedIn: boolean;
  readonly back: string | null;
}): JSX.Element {
  // The form leaves with the button that was pressed: the keyboard goes to the answer.
  const line = useRef<HTMLParagraphElement>(null);
  useLayoutEffect(() => {
    if (props.sent && document.activeElement === document.body) line.current?.focus();
  }, [props.sent]);
  return (
    <>
      <p ref={line} class="otp-thanks" role="status" aria-live="polite" tabIndex={-1}>
        {props.sent ? "Thank you. Your report was sent." : ""}
        {props.sent && props.signedIn ? " You can see here when it's done." : ""}
      </p>
      {props.sent && (
        <p class="otp-actions">
          {props.back === null ? (
            <span>You can close this tab.</span>
          ) : (
            <a href={props.back}>Back to where you were</a>
          )}
        </p>
      )}
    </>
  );
}

export function ProblemApp(props: ProblemProps): JSX.Element {
  const query = useMemo(() => new URLSearchParams(props.search), [props.search]);
  const from = problemFrom(query.get("from"));
  const token = useMemo(() => loadRemembered(props.storage).token, [props.storage]);
  const { about, who } = useServer(props, token);
  const [draft, setDraft] = useState<Draft>({ kind: "wrong", text: "", mayEmail: false });
  const [phase, setPhase] = useState<Phase>({ kind: "writing" });
  const size = useWindowSize();
  const context: Context = {
    from,
    version: about?.version ?? "unknown",
    extension: extensionOf(query),
    client: clientFacts(props.userAgent),
    width: size.width,
    height: size.height,
  };
  const report = buildReport(draft, context, who.email);
  const off = about !== undefined && about !== null && !about.on;
  const sent = phase.kind === "sent";
  const mine = useMine(props, who, token, sent);
  const canSend = phase.kind !== "sending" && report.text !== "" && !off;

  const submit = (event: Event): void => {
    event.preventDefault();
    if (!canSend) return;
    setPhase({ kind: "sending" });
    void sendReport(props.fetch, props.serverUrl, who.useKey ? token : null, report).then(
      (result) =>
        setPhase(
          result.kind === "sent" ? { kind: "sent" } : { kind: "failed", message: result.message },
        ),
    );
  };

  return (
    <div class="ots-frame">
      <PageHeader page={null} title="Report a problem" />
      <section class="ots-card" aria-label="Your report">
        {!sent && !off && (
          <p class="ots-meaning">
            Say what is wrong, what looks off, or what you'd like to see. Only the person who runs
            the app reads it.
          </p>
        )}
        <Thanks sent={sent} signedIn={who.account} back={backPath(from)} />
        {off && <p role="status">Reports are switched off here.</p>}
        {!sent && !off && (
          <ProblemForm
            draft={draft}
            onDraft={setDraft}
            canEmail={who.email}
            rows={sentRows(report, who.account)}
            phase={phase}
            canSend={canSend}
            onSubmit={submit}
          />
        )}
      </section>
      {mine.length > 0 && <YourReports reports={mine} />}
      <SiteFooter current="/app/problem/" />
    </div>
  );
}
