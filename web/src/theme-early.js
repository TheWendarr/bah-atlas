// D41: loaded as a classic script in each page's <head>, so a stored Light or Dark choice
// is on <html> before the first paint and the page never flashes the other theme. It is a
// file rather than inline code, because the site's policy allows no inline script.
(function () {
  try {
    var theme = localStorage.getItem("bah-atlas:theme");
    if (theme === "light" || theme === "dark") document.documentElement.dataset.theme = theme;
  } catch (error) {
    // No storage: the page follows the system.
  }
})();
