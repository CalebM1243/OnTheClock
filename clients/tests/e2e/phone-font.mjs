// Fails unless this machine's Chromium draws system-ui in Inter, the stand-in for a phone's
// own font (.github/scripts/install-browser.sh sets it up). In a wider font the width checks
// blame the pages. "fc-match" isn't asked: it can say Inter where Chromium still uses another.
import { launchBrowser } from "./browser.mjs";

const browser = await launchBrowser();
try {
    const page = await browser.newPage();
    await page.setContent('<p style="font: 16px system-ui">Sunday Scaries</p>');
    const devtools = await page.context().newCDPSession(page);
    await devtools.send("DOM.enable");
    await devtools.send("CSS.enable");
    const { root } = await devtools.send("DOM.getDocument");
    const { nodeId } = await devtools.send("DOM.querySelector", {
        nodeId: root.nodeId,
        selector: "p",
    });
    const { fonts } = await devtools.send("CSS.getPlatformFontsForNode", { nodeId });
    const used = fonts.map((font) => font.familyName).join(", ");
    console.log(`system-ui is drawn in ${used}`);
    if (used !== "Inter") {
        console.error("::error::the pages need Inter here: see install-browser.sh");
        process.exitCode = 1;
    }
} finally {
    await browser.close();
}
