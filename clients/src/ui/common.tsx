/** Small pieces the panel's tabs share. */
import type { ComponentChildren, JSX } from "preact";

/**
 * The Handcuff mark: an H of two posts (the starter in amber, the backup in cream)
 * joined by a football. Drawn from the approved logo's own coordinates. The two post
 * colours are CSS variables so a light page can swap them for darker ones
 * (`--ot-mark-starter`, `--ot-mark-backup`); the fallbacks are the dark-page colours.
 * At 32 px and below the football's laces are left out: they would only be noise.
 */
export function Logo({ size = 22 }: { readonly size?: number }): JSX.Element {
  const starter = "var(--ot-mark-starter, #ffb224)";
  const backup = "var(--ot-mark-backup, #f6f1e6)";
  const cut = `ot-mark-cut-${size}`;
  const laces = `ot-mark-laces-${size}`;
  return (
    <svg
      width={size}
      height={size}
      viewBox="12 12 72 72"
      fill="none"
      aria-hidden="true"
      focusable="false"
    >
      <mask id={cut} maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">
        <rect width="96" height="96" fill="white" />
        <path d="M24 48Q48 21 72 48Q48 75 24 48Z" fill="black" />
      </mask>
      <g mask={`url(#${cut})`}>
        <rect x="17" y="16" width="17" height="64" rx="8.5" fill={starter} />
        <rect x="62" y="16" width="17" height="64" rx="8.5" fill={backup} />
      </g>
      {size > 32 ? (
        <>
          <mask id={laces} maskUnits="userSpaceOnUse" x="0" y="0" width="96" height="96">
            <path d="M29.5 48Q48 26 66.5 48Q48 70 29.5 48Z" fill="white" />
            <path
              d="M41 48H55M44 44v8M52 44v8"
              stroke="black"
              stroke-width="2.6"
              stroke-linecap="round"
            />
          </mask>
          <rect x="24" y="30" width="48" height="36" fill={starter} mask={`url(#${laces})`} />
        </>
      ) : (
        <path d="M29.5 48Q48 26 66.5 48Q48 70 29.5 48Z" fill={starter} />
      )}
    </svg>
  );
}

/** The wait for a draft's board or its first advice: grey shapes where the clock, the tabs
 * and the best pick will be, so the draft is on screen while it connects and nothing moves
 * when it comes. Only the sentence is announced. */
export function Waiting(props: {
  /** The clock and the tabs are still to come too (before the first board). */
  readonly whole?: boolean;
  readonly children: ComponentChildren;
}) {
  return (
    <div class="otc-wait" data-whole={props.whole ? "true" : "false"}>
      <div class="otc-shapes" aria-hidden="true">
        {props.whole ? (
          <>
            <span class="otc-shape" data-is="clock" />
            <span class="otc-shape-tabs">
              <span class="otc-shape" />
              <span class="otc-shape" />
              <span class="otc-shape" />
            </span>
          </>
        ) : null}
        <span class="otc-shape-card">
          <span class="otc-shape" data-is="short" />
          <span class="otc-shape-pick">
            <span class="otc-shape" data-is="disc" />
            <span class="otc-shape-lines">
              <span class="otc-shape" data-is="name" />
              <span class="otc-shape" data-is="short" />
            </span>
            <span class="otc-shape" data-is="value" />
          </span>
          <span class="otc-shape" />
          <span class="otc-shape" data-is="long" />
        </span>
      </div>
      <div class="otc-empty-text" role="status">
        {props.children}
      </div>
    </div>
  );
}

/** Nothing to list yet: a mark (a spinner while waiting), the reason, and any buttons
 * that can help, kept together in the middle of the body. */
export function Empty(props: {
  readonly busy?: boolean;
  readonly children: ComponentChildren;
  readonly actions?: ComponentChildren;
}) {
  return (
    <div class="otc-empty">
      {props.busy ? (
        <div class="otc-spinner" aria-hidden="true" />
      ) : (
        <span class="otc-empty-mark" aria-hidden="true">
          <Logo size={20} />
        </span>
      )}
      <div class="otc-empty-text" role="status">
        {props.children}
      </div>
      {props.actions ?? null}
    </div>
  );
}

export function Notes({ notes }: { readonly notes: readonly string[] }) {
  if (notes.length === 0) return null;
  return (
    <div class="otc-notes">
      {notes.map((note) => (
        <span key={note}>{note}</span>
      ))}
    </div>
  );
}
