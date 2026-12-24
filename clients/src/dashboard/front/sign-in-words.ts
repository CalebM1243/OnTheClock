import type { Signup } from "../../site/account-probe";

/** The words that change with who may sign up. */
export function signInWords(signup: Signup): { readonly button: string; readonly note: string } {
  if (signup === "open") {
    return { button: "Sign in with Google", note: "Free. No invite needed." };
  }
  if (signup === "full") {
    return {
      button: "Sign in with Google (full for new people)",
      note: "Free, but full for new people right now. If you already have an account, sign in.",
    };
  }
  return {
    button: "Sign in with Google (invite only)",
    note: "Free, and invite only for now. Use the Google account you were invited with.",
  };
}
