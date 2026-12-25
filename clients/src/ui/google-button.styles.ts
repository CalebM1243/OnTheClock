/** The "Sign in with Google" button's own styles (ui/GoogleButton.tsx). `a[href]` so that no
 * page's link colour wins over Google's. */
export const GOOGLE_CSS = `a[href].otd-google { display: flex; flex: none; align-items: center; justify-content: center; gap: 12px; box-sizing: border-box; min-height: 48px; padding: 0 14px; border: 1px solid #747775; border-radius: var(--ot-radius-md); background: #fff; color: #1f1f1f; font: 500 clamp(17px, 1.0625rem, 34px)/1.43 "Google Sans Signin", Roboto, Arial, sans-serif; text-decoration: none; }
.otd-google svg { flex: none; width: 24px; height: 24px; }`;
