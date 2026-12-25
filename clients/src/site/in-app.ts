/**
 * Whether the page is open inside another app (Instagram, Facebook and the like), where
 * Google refuses to sign anyone in ("Error 403: disallowed_useragent", issue #1704). The
 * apps publish no list of the names they send and they change them, so this can be wrong
 * both ways: what is shown for it still offers the sign-in (ui/InAppNotice.tsx).
 */
const NAMED_APPS =
  /FBAN|FBAV|Instagram|Line\/|Snapchat|musical_ly|BytedanceWebview|Twitter for|LinkedInApp/;

/** `standalone`: opened from the home screen, which on an iPhone says no "Safari/" either. */
export function inApp(agent: string, standalone: boolean): boolean {
  if (standalone) return false;
  if (NAMED_APPS.test(agent)) return true;
  // Android marks an app's own web view.
  if (agent.includes("Android") && agent.includes("; wv)")) return true;
  // On an iPhone or iPad every browser says "Safari/"; an app's own web view doesn't.
  return (
    /iPhone|iPad|iPod/.test(agent) &&
    agent.includes("AppleWebKit") &&
    agent.includes("Mobile/") &&
    !agent.includes("Safari/")
  );
}

/** `inApp` for this page. */
export function openedInApp(): boolean {
  if (typeof navigator === "undefined") return false;
  const standalone =
    (navigator as { readonly standalone?: boolean }).standalone === true ||
    (typeof matchMedia === "function" && matchMedia("(display-mode: standalone)").matches);
  return inApp(navigator.userAgent, standalone);
}
