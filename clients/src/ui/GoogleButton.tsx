/**
 * The one "Sign in with Google" button, drawn to Google's rules for it
 * (developers.google.com/identity/branding-guidelines, the light theme): the four-colour "G"
 * unchanged, white fill, a 1px #747775 edge, #1F1F1F words in Google Sans Medium, the same
 * in light and dark. Google's button is 40px high with a 20px mark and 14/20 words; ours is
 * that, a fifth larger, for the height of our other main buttons. So the words, the colours
 * and the mark here are not ours to restyle. The words and nothing else are the label:
 * anything more to say goes beside the button. Its styles are google-button.styles.ts.
 * Inside another app, where Google refuses the sign-in, BrowserFirst.tsx says so instead.
 */
import type { JSX } from "preact";

import { BrowserFirst } from "./BrowserFirst";

/** Google's own mark, from its button code. */
function Mark(): JSX.Element {
  return (
    <svg viewBox="0 0 48 48" aria-hidden="true" focusable="false">
      <path
        fill="#EA4335"
        d="M24 9.5c3.54 0 6.71 1.22 9.21 3.6l6.85-6.85C35.9 2.38 30.47 0 24 0 14.62 0 6.51 5.38 2.56 13.22l7.98 6.19C12.43 13.72 17.74 9.5 24 9.5z"
      />
      <path
        fill="#4285F4"
        d="M46.98 24.55c0-1.57-.15-3.09-.38-4.55H24v9.02h12.94c-.58 2.96-2.26 5.48-4.78 7.18l7.73 6c4.51-4.18 7.09-10.36 7.09-17.65z"
      />
      <path
        fill="#FBBC05"
        d="M10.53 28.59c-.48-1.45-.76-2.99-.76-4.59s.27-3.14.76-4.59l-7.98-6.19C.92 16.46 0 20.12 0 24c0 3.88.92 7.54 2.56 10.78l7.97-6.19z"
      />
      <path
        fill="#34A853"
        d="M24 48c6.48 0 11.93-2.13 15.89-5.81l-7.73-6c-2.15 1.45-4.92 2.3-8.16 2.3-6.26 0-11.57-4.22-13.47-9.91l-7.98 6.19C6.51 42.62 14.62 48 24 48z"
      />
    </svg>
  );
}

export function GoogleButton(props: { readonly href: string }): JSX.Element {
  return (
    <BrowserFirst href={props.href}>
      <a class="otd-google" href={props.href}>
        <Mark />
        Sign in with Google
      </a>
    </BrowserFirst>
  );
}
