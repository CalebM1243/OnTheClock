/** The draft order page: glue between the browser and `OrderApp`. */
import { DASHBOARD_CSS } from "../dashboard/styles";
import { mountPage } from "../site/Guard";
import { browserStore } from "../site/browser-store";
import { SITE_NAV_CSS } from "../ui/SiteNav";
import { OrderApp } from "./OrderApp";
import { ORDER_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + ORDER_CSS + SITE_NAV_CSS;
  document.head.append(style);
  mountPage(
    <OrderApp
      serverUrl={location.origin}
      storage={browserStore()}
      fetch={(url, init) => fetch(url, init)}
    />,
    host,
  );
}
