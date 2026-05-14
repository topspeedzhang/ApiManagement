/**
 * Client-side idle detection hook.
 *
 * Listens for user interaction events. If no interaction is detected for
 * `idleMinutes`, calls `onIdle()` (which should lock the vault).
 *
 * This works alongside the server-side auto-lock — whichever fires first wins.
 * The UI side is faster to respond (no 60s polling interval).
 */

import { useEffect, useRef } from "react";

const EVENTS = ["mousemove", "keydown", "mousedown", "touchstart", "wheel"];

export function useIdleLock(idleMinutes: number, onIdle: () => void) {
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  useEffect(() => {
    if (idleMinutes <= 0) return;

    const delay = idleMinutes * 60 * 1000;

    function reset() {
      if (timerRef.current) clearTimeout(timerRef.current);
      timerRef.current = setTimeout(onIdle, delay);
    }

    // Start the timer and reset on every interaction
    reset();
    EVENTS.forEach((e) => window.addEventListener(e, reset, { passive: true }));

    return () => {
      if (timerRef.current) clearTimeout(timerRef.current);
      EVENTS.forEach((e) => window.removeEventListener(e, reset));
    };
  }, [idleMinutes, onIdle]);
}
