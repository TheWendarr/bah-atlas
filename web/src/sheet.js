// C11 on phones: the detail panel is a bottom sheet (D32). Dragging its top edge down, or
// tapping the grab bar, lowers it to a strip that shows only the area's name and the
// selection line, so the reader can look at the map without closing the panel or losing
// the selection. Dragging up, tapping the strip or the grab bar raises it again. Tapping
// another area keeps the sheet where it is, so areas can be browsed by name with the sheet
// lowered. Closing the panel resets it, so the next area opens with the sheet up.

const PHONE = "(max-width: 640px)";
const TEXT = { lower: "Lower the details", raise: "Show the details" };
// Movement, in pixels, before a press on the sheet's top edge counts as a drag.
const SLOP = 6;
// Release speed, in pixels per millisecond, that settles the sheet in that direction.
const FLICK = 0.5;
// The parts of the sheet's top edge a drag may start from. Buttons there (close) keep
// their own taps.
const GRAB = ".sheet-handle, .panel-head, .panel-area, .panel-context, .compare-title";

export function createSheet(panel) {
  const phone = window.matchMedia(PHONE);
  const handle = document.createElement("button");
  handle.type = "button";
  handle.className = "sheet-handle";
  handle.setAttribute("aria-controls", panel.id);

  let collapsed = false;
  let drag = null;
  let swallowClick = false;

  // The strip's height: down to the selection line under the first section's title.
  function peekHeight() {
    const first = panel.querySelector("section");
    if (!first) return 0;
    const parts = first.querySelectorAll(":scope > .panel-head, :scope > .panel-area, :scope > .panel-context, :scope > h2");
    const last = parts[parts.length - 1] ?? first;
    return Math.min(panel.offsetHeight, last.offsetTop + last.offsetHeight + 12);
  }

  function setCollapsed(next) {
    collapsed = next && phone.matches && !panel.hidden;
    if (collapsed) {
      panel.scrollTop = 0;
      const peek = `${peekHeight()}px`;
      panel.style.setProperty("--sheet-peek", peek);
      document.body.style.setProperty("--sheet-peek", peek);
    }
    panel.classList.toggle("collapsed", collapsed);
    document.body.classList.toggle("panel-collapsed", collapsed);
    handle.setAttribute("aria-expanded", String(!collapsed));
    handle.setAttribute("aria-label", collapsed ? TEXT.raise : TEXT.lower);
  }

  function offsetOf(state) {
    return state ? panel.offsetHeight - peekHeight() : 0;
  }

  function endDrag(settle) {
    if (!drag) return;
    const { moved, offset, velocity } = drag;
    drag = null;
    panel.classList.remove("dragging");
    panel.style.transform = "";
    if (!moved) return;
    swallowClick = true;
    if (!settle) return setCollapsed(collapsed);
    const max = offsetOf(true);
    if (velocity > FLICK) setCollapsed(true);
    else if (velocity < -FLICK) setCollapsed(false);
    else setCollapsed(offset > max / 2);
  }

  panel.addEventListener("pointerdown", (event) => {
    if (!phone.matches || event.button !== 0 || drag) return;
    const target = event.target;
    if (target.closest("button:not(.sheet-handle), a, select, input, summary")) return;
    // Lowered, the whole strip is the top edge; raised, only the edge itself.
    if (!collapsed && !target.closest(GRAB)) return;
    drag = {
      id: event.pointerId,
      startY: event.clientY,
      base: offsetOf(collapsed),
      offset: offsetOf(collapsed),
      lastY: event.clientY,
      lastT: event.timeStamp,
      velocity: 0,
      moved: false,
    };
  });

  panel.addEventListener("pointermove", (event) => {
    if (!drag || event.pointerId !== drag.id) return;
    const dy = event.clientY - drag.startY;
    if (!drag.moved) {
      if (Math.abs(dy) < SLOP) return;
      drag.moved = true;
      panel.setPointerCapture(event.pointerId);
      panel.classList.add("dragging");
    }
    const dt = event.timeStamp - drag.lastT;
    if (dt > 0) drag.velocity = (event.clientY - drag.lastY) / dt;
    drag.lastY = event.clientY;
    drag.lastT = event.timeStamp;
    drag.offset = Math.min(Math.max(drag.base + dy, 0), offsetOf(true));
    panel.style.transform = `translateY(${drag.offset}px)`;
    event.preventDefault();
  });

  panel.addEventListener("pointerup", (event) => {
    if (drag && event.pointerId === drag.id) endDrag(true);
  });
  panel.addEventListener("pointercancel", (event) => {
    if (drag && event.pointerId === drag.id) endDrag(false);
  });

  // Runs before the panel's own click handler, so a drag never counts as a tap.
  panel.addEventListener(
    "click",
    (event) => {
      if (swallowClick) {
        swallowClick = false;
        event.stopPropagation();
        event.preventDefault();
        return;
      }
      if (event.target.closest(".sheet-handle")) {
        setCollapsed(!collapsed);
        return;
      }
      if (collapsed && !event.target.closest("button, a")) setCollapsed(false);
    },
    true,
  );

  // Keyboard focus never lands on a part of the sheet that is out of sight.
  panel.addEventListener("focusin", (event) => {
    if (collapsed && !event.target.closest(".sheet-handle, .panel-close")) setCollapsed(false);
  });

  phone.addEventListener("change", () => setCollapsed(collapsed));

  setCollapsed(false);
  return {
    handle,
    // Called after every render: a closed panel opens raised next time, and a lowered one
    // re-measures its strip, since a new area's name can wrap to another line.
    sync() {
      setCollapsed(panel.hidden ? false : collapsed);
    },
  };
}
