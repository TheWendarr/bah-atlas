// Every page: the phone menu. The links are written into each page by build.mjs; this
// opens and closes the sheet that holds them.

const LABELS = { open: "Open menu", close: "Close menu" };

export function initSite() {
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
