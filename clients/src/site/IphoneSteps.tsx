/**
 * How to add the site to an iPhone's or iPad's Home Screen. One list, shown by the "Phone
 * alerts" card and the "Keep Handcuff on your phone" card (the Guide says it in its own
 * page). Safari's words change between iOS versions: check them on a current iPhone.
 */
import type { JSX } from "preact";

export function IphoneSteps(props: {
  /** This browser uses an access key, which doesn't come along. */
  readonly withKey: boolean;
  /** Steps of the page's own, after these. */
  readonly children?: JSX.Element;
}): JSX.Element {
  return (
    <>
      <p class="otl-note">Sign in first, then add it: your sign-in comes along.</p>
      <ol class="otl-steps">
        <li>
          In Safari, tap <strong>Share</strong> (on newer iPhones it is behind the{" "}
          <strong>•••</strong> button).
        </li>
        <li>
          Choose <strong>Add to Home Screen</strong>, then <strong>Add</strong>. Leave{" "}
          <strong>Open as Web App</strong> on.
        </li>
        <li>
          Open Handcuff from your Home Screen.{" "}
          {props.withKey
            ? "Enter your key once more in the app."
            : "If it asks, sign in once there."}
        </li>
        {props.children}
      </ol>
      <p class="otl-note">
        Don't see Share? You may be inside another app. Open this page in Safari.
      </p>
    </>
  );
}
