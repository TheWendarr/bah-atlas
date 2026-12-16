// The Contact page. The address is put together here rather than written into the page,
// so that address-harvesting bots reading the HTML do not find it. Without scripts the page
// shows the address spelled out instead (the <noscript> text).

import "./pages.css";
import { initSite } from "./site.js";

initSite();

for (const link of document.querySelectorAll("[data-mail-user]")) {
  const address = `${link.dataset.mailUser}@${link.dataset.mailDomain}`;
  const subject = link.dataset.mailSubject ? `?subject=${encodeURIComponent(link.dataset.mailSubject)}` : "";
  link.href = `mailto:${address}${subject}`;
  if (link.hasAttribute("data-mail-show")) link.textContent = address;
  link.hidden = false;
}
document.documentElement.dataset.state = "ready";
