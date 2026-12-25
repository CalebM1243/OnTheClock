import type { Signup } from "../../site/account-probe";

export interface SignInWords {
  readonly button: string;
  /** The line beside the button where nothing else says it is free. */
  readonly note: string;
  /** What the front page still has to say under its own free line, short enough for one line
   * on a phone. Empty until the server has answered. */
  readonly underFree: string;
}

/** The words that change with who may sign up. Until the server has answered (`null`, and in
 * the page drawn at build time) the button is plain and the line under it is empty, so
 * nothing about invites shows and nothing changes when the answer comes. */
export function signInWords(signup: Signup | null): SignInWords {
  if (signup === null) return { button: "Sign in with Google", note: "", underFree: "" };
  if (signup === "open") {
    return {
      button: "Sign in with Google",
      note: "Free. No invite needed.",
      underFree: "No invite needed.",
    };
  }
  if (signup === "full") {
    return {
      button: "Sign in with Google (full for new people)",
      note: "Free, but full for new people right now. If you already have an account, sign in.",
      underFree: "If you already have an account, sign in.",
    };
  }
  return {
    button: "Sign in with Google (invite only)",
    note: "Free, and invite only for now. Use the Google account you were invited with.",
    underFree: "Use the Google account you were invited with.",
  };
}
