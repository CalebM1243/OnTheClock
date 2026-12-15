/** Small pieces the panel's tabs share. */
import type { ComponentChildren, JSX } from "preact";

export function Logo({ size = 22 }: { readonly size?: number }): JSX.Element {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      stroke-width="2.2"
      stroke-linecap="round"
      aria-hidden="true"
    >
      <circle cx="12" cy="13" r="8" />
      <path d="M12 9v4l2.5 2.5M9.5 2.5h5" />
    </svg>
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
