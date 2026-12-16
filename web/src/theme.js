// D41: the reader's theme. It opens in the system's colour scheme and follows it, until
// the reader picks Light or Dark; that choice is kept in this browser (and every open tab
// of the site follows it) until they pick System again. Nothing here runs on import, so
// the map module can still be loaded in Node for the style tests.

export const THEME_KEY = "bah-atlas:theme";
export const CHOICES = ["system", "light", "dark"];
const DARK_SCHEME = "(prefers-color-scheme: dark)";
const EVENT = "bah-atlas:theme";

// The stored choice, or "system". Storage can be missing or throw (a private window,
// blocked site data); the page then simply follows the system.
export function preference() {
  try {
    const stored = globalThis.localStorage?.getItem(THEME_KEY);
    return CHOICES.includes(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

const systemTheme = () => (globalThis.matchMedia?.(DARK_SCHEME).matches ? "dark" : "light");

// The theme the page is drawn in now: the reader's choice, or else the system's.
export function currentTheme() {
  const chosen = globalThis.document?.documentElement.dataset.theme;
  return chosen === "light" || chosen === "dark" ? chosen : systemTheme();
}

// The chosen theme goes on <html data-theme>, which site.css reads; System removes it, so
// the stylesheet's media query decides again. The browser bar follows the page's ground.
function apply(choice) {
  const root = document.documentElement;
  if (choice === "light" || choice === "dark") root.dataset.theme = choice;
  else delete root.dataset.theme;
  const ground = getComputedStyle(root).getPropertyValue("--ground").trim();
  for (const meta of document.querySelectorAll('meta[name="theme-color"]')) {
    if (!meta.dataset.scheme) meta.dataset.scheme = meta.getAttribute("content");
    meta.setAttribute("content", choice === "system" ? meta.dataset.scheme : ground);
  }
}

export function setPreference(choice) {
  if (!CHOICES.includes(choice)) return;
  try {
    if (choice === "system") globalThis.localStorage?.removeItem(THEME_KEY);
    else globalThis.localStorage?.setItem(THEME_KEY, choice);
  } catch {
    // Not kept, but this page still changes.
  }
  apply(choice);
  window.dispatchEvent(new CustomEvent(EVENT));
}

// Calls back with the theme now drawn whenever it may have changed: a choice on this page,
// a choice made in another tab of the site, or a change of the system's scheme.
export function onThemeChange(callback) {
  const notify = () => callback(currentTheme());
  window.addEventListener(EVENT, notify);
  globalThis.matchMedia?.(DARK_SCHEME).addEventListener("change", notify);
  window.addEventListener("storage", (event) => {
    if (event.key !== THEME_KEY && event.key !== null) return;
    apply(preference());
    window.dispatchEvent(new CustomEvent(EVENT));
  });
}

// Run once per page load: settles the browser bar for a stored choice. The early script
// (theme-early.js) has already put the choice on <html> before the first paint.
export function startTheme() {
  apply(preference());
}
