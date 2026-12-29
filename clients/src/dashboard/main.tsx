/**
 * The dashboard's first page (/app/). A stranger, with nothing saved here, gets the front
 * page; everyone else gets the draft page exactly as before. Each is fetched only for the
 * visit that needs it, so a stranger never downloads the live-draft code and a person
 * on draft night never downloads the front page.
 */
import { isStranger } from "./front/stranger";
import { browserStore } from "../site/browser-store";

/** Tells the boot guard (public/boot-guard.js) that the piece is on its way, so a slow
 * download is waited for, not taken for a lost script; a failed one hands it back. */
function loading<T>(host: HTMLElement, piece: Promise<T>): Promise<T> {
  const text = host.querySelector("[data-boot]");
  text?.setAttribute("data-pending", "");
  return piece.catch((error: unknown) => {
    text?.removeAttribute("data-pending");
    window.dispatchEvent(new Event("otc-boot-lost"));
    throw error;
  });
}

const host = document.getElementById("app");
if (host !== null) {
  if (isStranger(browserStore(), location.search, location.hash)) {
    void loading(host, import("./front/open")).then(({ openFront }) => openFront(host));
  } else {
    void loading(host, import("./boot-app")).then(({ bootApp }) => bootApp(host));
  }
}
