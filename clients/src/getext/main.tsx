/** The extension page: glue between the browser and `GetExtensionApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { STATS_CSS } from "../stats/styles";
import { GetExtensionApp } from "./GetExtensionApp";
import { isPhone, needsChrome } from "./load";
import { GETEXT_CSS } from "./styles";
import { mountPage } from "../site/Guard";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + GETEXT_CSS;
  document.head.append(style);
  const share =
    typeof navigator.share === "function"
      ? (data: { title: string; url: string }) => navigator.share(data)
      : undefined;
  const copy =
    typeof navigator.clipboard?.writeText === "function"
      ? (text: string) => navigator.clipboard.writeText(text)
      : undefined;
  const phone = isPhone(navigator.userAgent, matchMedia("(pointer: coarse)").matches);
  mountPage(
    <GetExtensionApp
      origin={location.origin}
      phone={phone}
      chrome={needsChrome(navigator.userAgent, phone)}
      fetch={(url) => fetch(url)}
      share={share}
      copy={copy}
    />,
    host,
  );
}
