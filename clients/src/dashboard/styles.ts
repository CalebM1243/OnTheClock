/** The dashboard page's own styles: the setup form and the full-screen frame around
 * the panel (the panel's are in ui/styles.ts). */
export const DASHBOARD_CSS = `
html, body { margin: 0; height: 100%; background: #0f1318; color: #eef1f5; font: 16px/1.45 Inter, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; }
#app { height: 100dvh; display: flex; justify-content: center; }
#app > .otc { max-width: 520px; }
@media (min-width: 560px) { #app { padding: 16px; box-sizing: border-box; } #app > .otc { border: 1px solid #2a323d; border-radius: 16px; } }
.otd-setup { width: 100%; max-width: 440px; margin: auto; padding: 32px 22px; box-sizing: border-box; display: flex; flex-direction: column; gap: 18px; }
.otd-setup h1 { margin: 0; font-size: 26px; display: flex; gap: 10px; align-items: center; }
.otd-setup h1 svg { color: #ffb224; }
.otd-setup p { margin: 0 0 6px; color: #a7b1bf; }
.otd-setup label { display: flex; flex-direction: column; gap: 6px; font-weight: 600; font-size: 14px; }
.otd-setup small { font-weight: 400; color: #a7b1bf; }
.otd-setup input { height: 48px; border-radius: 12px; border: 1px solid #2a323d; background: #171c23; color: #eef1f5; padding: 0 14px; font: inherit; }
.otd-setup button { height: 50px; border-radius: 12px; border: 0; background: #ffb224; color: #1a1304; font: inherit; font-weight: 700; cursor: pointer; }
.otd-setup input:focus-visible, .otd-setup button:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otd-problem { color: #ff8a5c; font-size: 14px; }
.otd-google { display: flex; align-items: center; justify-content: center; height: 50px; border-radius: 12px; background: #eef1f5; color: #14181f; font-weight: 700; text-decoration: none; }
.otd-google:focus-visible, .otd-link:focus-visible, .otd-key summary:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otd-key summary { cursor: pointer; color: #a7b1bf; font-size: 14px; min-height: 32px; }
.otd-key label { margin-top: 10px; }
.otd-who { color: #eef1f5 !important; }
.otd-privacy { margin: 4px 0 0; display: flex; flex-direction: column; align-items: center; }
.otd-privacy a { display: inline-flex; align-items: center; min-height: 44px; color: #8ab8ff; font-size: 14px; font-weight: 600; }
.otd-privacy a:focus-visible { outline: 2px solid #8ab8ff; outline-offset: 2px; }
.otd-setup .otd-link { height: auto; padding: 0; background: none; color: #8ab8ff; font-weight: 600; text-decoration: underline; border-radius: 0; min-height: 24px; }
`;
