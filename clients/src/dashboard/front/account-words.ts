/**
 * What the account page, the sign-in gate and the access-key form say that depends on who
 * may sign up (#1479). Only a server that lets in invited people is allowed to talk about
 * invites: until it has answered (`null`) the words hold either way.
 */
import type { Signup } from "../../site/account-probe";

export interface AccountWords {
  /** Before deleting the account: whether there is a way back. */
  readonly deleting: string;
  /** Who may join, above the sign-in form; `null` where nothing needs saying. */
  readonly gate: string | null;
  /** Above the access-key form, where Google sign-in is offered. */
  readonly signInFirst: string;
  /** Above the access-key form, where a key is the only way in. */
  readonly keyOnly: string;
  /** Who to ask when a key doesn't work. */
  readonly askForKey: string;
}

const NEUTRAL: AccountWords = {
  deleting: "It can't be undone.",
  gate: null,
  signInFirst: "Sign in to use this page.",
  keyOnly: "Enter your access key to use this page.",
  askForKey: "ask the person who gave you the key for a new one",
};

const WORDS: Readonly<Record<Signup, AccountWords>> = {
  invite: {
    deleting:
      "Your email comes off the invite list, so coming back takes a new invite. It can't be undone.",
    gate: "Handcuff is invite only for now.",
    signInFirst:
      "This page is open to invited users. Sign in with the Google account you were invited with.",
    keyOnly: "This page is open to invited users. Enter your access key.",
    askForKey: "ask the person who invited you for a new one",
  },
  // "Later", not "any time": the server holds a new account to one a day, and to its caps.
  open: { ...NEUTRAL, deleting: "You can sign up again later. It can't be undone." },
  full: {
    ...NEUTRAL,
    deleting:
      "Sign-up is full for new people right now, so you may not be able to come back yet. " +
      "It can't be undone.",
    gate: "Handcuff is full for new people right now.",
  },
};

export function accountWords(signup: Signup | null | undefined): AccountWords {
  return signup === null || signup === undefined ? NEUTRAL : WORDS[signup];
}
