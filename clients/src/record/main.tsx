/** The lineup record page: glue between the browser and `RecordApp`. */
import { fetchEarly } from "../core/early";
import { DASHBOARD_CSS } from "../dashboard/styles";
import { browserStore } from "../site/browser-store";
import { TAP_CSS } from "../player/Tap";
import { mountPage } from "../site/Guard";
import { STATS_CSS } from "../stats/styles";
import { RecordApp } from "./RecordApp";
import { RECORD_CSS } from "./styles";

const host = document.getElementById("app");
if (host !== null) {
  const style = document.createElement("style");
  style.textContent = DASHBOARD_CSS + STATS_CSS + RECORD_CSS + TAP_CSS;
  document.head.append(style);
  mountPage(
    <RecordApp serverUrl={location.origin} storage={browserStore()} fetch={fetchEarly} />,
    host,
  );
}
