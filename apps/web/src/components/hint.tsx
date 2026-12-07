"use client";

import { useRef, type ReactNode } from "react";

import Icon from "./icons";

// The explanation of a value: it shows on mouse hover or when tapping the value
// on the phone (which "selects" it, like the Tab key on a keyboard). Opening
// and closing are CSS only (group-hover, group-focus).
//
// align: where the tooltip opens relative to the value. At the screen edges
// "left" or "right" help, but are not enough: the same card on the phone sits
// on the left or on the right depending on the row. So when the tooltip opens,
// place() measures it and moves it inside the screen (and below the value if
// there is no room above). The offset is written with JavaScript
// (element.style): the Content-Security-Policy blocks styles written into the
// page (ADR-0005), not those set by a script. When closed the tooltip is
// "hidden" and not just transparent: an invisible but present tooltip would
// widen the page and bring up horizontal scrolling.
const EDGE = 8;
// The height of the top bar, which stays fixed above the page.
const TOPBAR = 64;

export default function Hint({
  text,
  children,
  align = "center",
  icon = false,
}: {
  text: string;
  children?: ReactNode;
  align?: "center" | "left" | "right";
  icon?: boolean;
}) {
  const bubble = useRef<HTMLSpanElement>(null);
  const position = {
    center: "left-1/2 -translate-x-1/2",
    left: "left-0",
    right: "right-0",
  }[align];

  function place() {
    const el = bubble.current;
    if (!el) return;
    // Start again from the position written in the classes, then measure on the
    // next frame, when the tooltip is visible.
    el.style.transform = "";
    el.style.top = "";
    el.style.bottom = "";
    el.style.marginTop = "";
    requestAnimationFrame(() => {
      let box = el.getBoundingClientRect();
      if (box.width === 0) return;
      if (box.top < TOPBAR + EDGE) {
        el.style.top = "100%";
        el.style.bottom = "auto";
        el.style.marginTop = "8px";
        box = el.getBoundingClientRect();
      }
      const right = document.documentElement.clientWidth - EDGE;
      const shift = box.left < EDGE ? EDGE - box.left : box.right > right ? right - box.right : 0;
      if (shift) el.style.transform = `translateX(${Math.round(shift)}px)`;
    });
  }

  return (
    <span
      tabIndex={0}
      onMouseEnter={place}
      onFocus={place}
      className="group/hint relative inline-flex max-w-full cursor-help items-center gap-1 rounded outline-none focus-visible:ring-2 focus-visible:ring-panel/30"
    >
      {children}
      {icon && (
        <span className="text-muted">
          <Icon name="info" size={14} />
        </span>
      )}
      <span
        ref={bubble}
        role="tooltip"
        className={`pointer-events-none absolute bottom-full z-30 mb-2 hidden w-max max-w-[min(16rem,calc(100vw-16px))] rounded-lg bg-panel px-3 py-2 text-left text-xs leading-snug font-medium tracking-normal whitespace-normal text-white normal-case shadow-lg group-hover/hint:block group-focus/hint:block ${position}`}
      >
        {text}
      </span>
    </span>
  );
}
