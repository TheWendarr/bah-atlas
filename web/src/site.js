// Every page: the phone menu and the theme switch. The links and the switch's buttons are
// written into each page by build.mjs; this opens and closes the menu and the theme list,
// and applies a choice.

import { onThemeChange, preference, setPreference, startTheme } from "./theme.js";

const LABELS = { open: "Open menu", close: "Close menu" };
const THEME_NAMES = { system: "System", light: "Light", dark: "Dark" };

// D41: the header's theme button opens a list (System, Light, Dark); on phones the same
// three choices sit in the menu under "Appearance". Every [data-theme-choice] button on
// the page shows the current choice with aria-pressed.
function initThemeSwitch() {
  startTheme();
  const button = document.getElementById("theme-button");
  const list = document.getElementById("theme-menu");
  const choices = [...document.querySelectorAll("[data-theme-choice]")];

  function show() {
    const chosen = preference();
    for (const choice of choices) choice.setAttribute("aria-pressed", String(choice.dataset.themeChoice === chosen));
    if (!button) return;
    for (const icon of button.querySelectorAll("[data-icon]")) icon.toggleAttribute("hidden", icon.dataset.icon !== chosen);
    button.setAttribute("aria-label", `Theme: ${THEME_NAMES[chosen]}`);
  }

  function setOpen(open) {
    if (!button || !list) return;
    list.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
  }

  for (const choice of choices) {
    choice.addEventListener("click", () => {
      setPreference(choice.dataset.themeChoice);
      if (list?.contains(choice)) {
        setOpen(false);
        button.focus();
      }
    });
  }
  button?.addEventListener("click", () => {
    setOpen(list.hidden);
    if (!list.hidden) list.querySelector('[aria-pressed="true"]')?.focus();
  });
  document.addEventListener("click", (event) => {
    if (list && !list.hidden && !event.target.closest(".theme-switch")) setOpen(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && list && !list.hidden) {
      // Escape closes the list only; the map's own Escape (closing an area) waits.
      event.stopImmediatePropagation();
      setOpen(false);
      button.focus();
    }
  });
  onThemeChange(show);
  show();
}

export function initSite() {
  initThemeSwitch();
  const button = document.getElementById("menu-button");
  const menu = document.getElementById("site-menu");
  if (!button || !menu) return { isOpen: () => false };
  const header = button.closest("header");

  function set(open) {
    if (open) menu.style.top = `${header.getBoundingClientRect().bottom}px`;
    menu.hidden = !open;
    button.setAttribute("aria-expanded", String(open));
    button.setAttribute("aria-label", open ? LABELS.close : LABELS.open);
    button.querySelector(".icon-open").toggleAttribute("hidden", open);
    button.querySelector(".icon-close").toggleAttribute("hidden", !open);
    document.body.classList.toggle("menu-open", open);
  }

  button.addEventListener("click", () => set(menu.hidden));
  // A link, or an action marked to close it, closes the menu.
  menu.addEventListener("click", (event) => {
    if (event.target.closest("a, [data-close-menu]")) set(false);
  });
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !menu.hidden) {
      // Escape closes the menu only; the map's own Escape (closing an area) waits.
      event.stopImmediatePropagation();
      set(false);
      button.focus();
    }
  });
  matchMedia("(min-width: 641px)").addEventListener("change", (event) => {
    if (event.matches) set(false);
  });
  return { isOpen: () => !menu.hidden };
}
