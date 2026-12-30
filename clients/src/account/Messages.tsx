/**
 * "Messages from the last two weeks" in the account page's alerts card (docs/ALERTS.md,
 * "Reading them again"): what was sent, when, and where its tap leads, also when no phone
 * got it. Read when the row is opened.
 */
import type { JSX } from "preact";
import { useEffect, useRef, useState } from "preact/hooks";

import type { MessageOut } from "../core/api.gen";
import type { LeagueFetch } from "../league/load";
import { messages } from "./alert-messages";

export const MESSAGES_LABEL = "Messages from the last two weeks";
export const NO_MESSAGES = "Nothing yet. Alerts you get will be listed here for two weeks.";
export const NOT_DELIVERED = "Not delivered";
export const NOT_DELIVERED_HELP =
  "No phone took it. Check that alerts are on for your phone and that it has a signal.";
export const MESSAGES_UNREAD = "Couldn't read your messages.";
export const CLEAR = "Delete these messages";
export const CLEAR_FAILED = "Couldn't delete them. Try again in a moment.";
/** The address of the row: This week's line leads here. */
export const HASH = "#alert-messages";

/** What a message's `until` was the last moment for. */
const BEFORE: Record<MessageOut["kind"], string> = {
  kickoff: "before kickoff",
  saturday: "before kickoff",
  waivers: "before kickoff",
  evening: "before claims ran",
  midweek: "good until",
  draft: "before your draft",
  deadline: "before the trade deadline",
  recap: "good until",
  status: "good until",
  final: "good until",
  touchdown: "good until",
  news: "good until",
};

/** "Sun 1:00 PM", in the phone's zone; with the date for when a message was sent. */
export function clock(seconds: number, dated = false): string {
  const when = new Date(seconds * 1000);
  const day = when.toLocaleDateString("en-US", {
    weekday: "short",
    ...(dated ? { month: "short", day: "numeric" } : {}),
  });
  const time = when.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" });
  return `${day}${dated ? "," : ""} ${time}`;
}

function Message(props: { readonly message: MessageOut; readonly now: number }): JSX.Element {
  const { message } = props;
  const past = typeof message.until === "number" && message.until * 1000 <= props.now;
  // Only a page of this site is linked.
  const link = !past && message.url.startsWith("/app/") ? message.url : null;
  const inner = (
    <>
      <small>{clock(message.at, true)}</small>
      <strong>{message.title}</strong>
      <span class="ota-message-body">{message.body}</span>
    </>
  );
  return (
    <li data-past={past || undefined}>
      {link === null ? (
        <div class="ota-message">{inner}</div>
      ) : (
        <a class="ota-message" href={link}>
          {inner}
        </a>
      )}
      {past && <small>{`${BEFORE[message.kind]}, ${clock(message.until)}`}</small>}
      {!message.sent && (
        <p class="ota-undelivered">
          <strong>{NOT_DELIVERED}.</strong> {NOT_DELIVERED_HELP}
        </p>
      )}
    </li>
  );
}

interface Props {
  readonly serverUrl: string;
  readonly fetch: LeagueFetch;
  readonly token: string;
  readonly now?: () => number;
}

/** The list, asked for when the row is opened and again with "Try again". */
function useMessages(props: Props, open: boolean) {
  const { serverUrl, fetch, token } = props;
  const [list, setList] = useState<readonly MessageOut[] | "loading" | null>("loading");
  const [problem, setProblem] = useState(false);
  const [busy, setBusy] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    if (!open) return undefined;
    let live = true;
    void messages(fetch, serverUrl, token).then((found) => {
      if (live) setList(found);
    });
    return () => {
      live = false;
    };
  }, [serverUrl, fetch, token, open, attempt]);
  const retry = (): void => {
    setList("loading");
    setAttempt((n) => n + 1);
  };
  const clear = (): void => {
    if (busy) return;
    setBusy(true);
    setProblem(false);
    void messages(fetch, serverUrl, token, "DELETE").then((found) => {
      setBusy(false);
      setProblem(found === null);
      if (found !== null) setList(found);
    });
  };
  return { list, problem, busy, retry, clear };
}

export function Messages(props: Props): JSX.Element {
  const [open, setOpen] = useState(() => location.hash === HASH);
  const row = useRef<HTMLDetailsElement>(null);
  const { list, problem, busy, retry, clear } = useMessages(props, open);
  const linked = useRef(location.hash === HASH);
  const read = list !== "loading";
  // The row arrives after the page, so the browser can't find the address by itself.
  useEffect(() => {
    if (linked.current && read) row.current?.scrollIntoView();
  }, [read]);
  const now = (props.now ?? Date.now)();
  const rows = list === "loading" ? null : list;
  return (
    <details
      class="ota-fold ota-messages"
      id="alert-messages"
      ref={row}
      open={open}
      onToggle={(event) => setOpen(event.currentTarget.open)}
    >
      <summary>{MESSAGES_LABEL}</summary>
      {list === "loading" && <p class="ots-status">Loading…</p>}
      {list === null && (
        <>
          <p>{MESSAGES_UNREAD}</p>
          <button type="button" class="ot-btn" onClick={retry}>
            Try again
          </button>
        </>
      )}
      {rows?.length === 0 && <p class="ots-meaning">{NO_MESSAGES}</p>}
      {rows !== null && rows.length > 0 && (
        <>
          <ul class="ota-message-list">
            {rows.map((message, i) => (
              <Message key={`${message.at}-${i}`} message={message} now={now} />
            ))}
          </ul>
          <button type="button" class="ot-btn" aria-disabled={busy || undefined} onClick={clear}>
            {CLEAR}
          </button>
        </>
      )}
      {problem && (
        <p class="otd-problem" role="alert">
          {CLEAR_FAILED}
        </p>
      )}
    </details>
  );
}
