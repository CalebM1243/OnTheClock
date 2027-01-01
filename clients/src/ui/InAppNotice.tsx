/** What stands where the sign-in button was, in a page opened inside another app (issue
 * #1704). Loaded by BrowserFirst.tsx only there, its styles with it. */
import type { JSX } from "preact";
import { useState } from "preact/hooks";

const STYLES = `.otd-inapp { display: flex; flex-direction: column; align-items: stretch; gap: 10px; box-sizing: border-box; width: 100%; padding: 14px; border: 1px solid var(--ot-line-strong); border-radius: var(--ot-radius-lg); background: var(--ot-surface); color: var(--ot-text); text-align: left; }
.otd-inapp p { margin: 0; overflow-wrap: anywhere; }
.otd-inapp p.otd-inapp-title { color: var(--ot-text); font-weight: 700; font-size: var(--ot-text-md); }
.otd-inapp-how { color: var(--ot-text-2); font-size: var(--ot-text-base); }
.otd-inapp button.otd-inapp-copy { min-height: 48px; border: 0; border-radius: var(--ot-radius-md); background: var(--ot-accent); color: var(--ot-accent-ink); font: inherit; font-weight: 700; cursor: pointer; }
.otd-inapp-address { user-select: all; -webkit-user-select: all; padding: 8px; border-radius: var(--ot-radius-md); background: var(--ot-inset); font-size: var(--ot-text-sm); }
.otd-inapp .otd-inapp-anyway { align-self: center; display: inline-flex; align-items: center; min-height: 44px; margin: -4px 0; padding: 0 8px; border: 0; background: none; box-shadow: none; color: var(--ot-link); font: inherit; font-size: var(--ot-text-sm); font-weight: 400; text-decoration: underline; cursor: pointer; }`;

export function InAppNotice(props: {
  readonly href: string;
  readonly anyway?: JSX.Element | undefined;
}): JSX.Element {
  const [copied, setCopied] = useState<"yes" | "refused" | null>(null);
  // As it is at the press: the page can change its address without drawing this again.
  const [address, setAddress] = useState("");
  const copy = (): void => {
    const address = location.href;
    setAddress(address);
    const clipboard = navigator.clipboard as Clipboard | undefined;
    if (clipboard === undefined) {
      setCopied("refused");
      return;
    }
    clipboard.writeText(address).then(
      () => setCopied("yes"),
      () => setCopied("refused"),
    );
  };
  return (
    <div class="otd-inapp">
      <style>{STYLES}</style>
      <p class="otd-inapp-title">Open this page in your browser to sign in</p>
      <p class="otd-inapp-how">
        Google doesn't allow sign-in inside other apps. Tap the app's menu (⋯ or ⋮), then "Open in
        browser". On an iPhone it may say "Open in Safari".
      </p>
      <button type="button" class="otd-inapp-copy" onClick={copy}>
        Copy the link
      </button>
      {copied === "yes" && <p role="status">Copied. Paste it in Safari or Chrome.</p>}
      {copied === "refused" && (
        <>
          <p role="status">Copying didn't work. Select this address and copy it:</p>
          <p class="otd-inapp-address">{address}</p>
        </>
      )}
      {props.anyway ?? (
        <a class="otd-inapp-anyway" href={props.href}>
          Try signing in anyway
        </a>
      )}
    </div>
  );
}
