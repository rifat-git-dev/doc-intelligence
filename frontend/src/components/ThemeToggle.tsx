"use client";

import { motion } from "framer-motion";
import { Monitor, Moon, Sun } from "lucide-react";
import { useSyncExternalStore } from "react";

const MODES = ["light", "dark", "system"] as const;
type Mode = (typeof MODES)[number];
const ICON = { light: Sun, dark: Moon, system: Monitor };
const LABEL = { light: "Light", dark: "Dark", system: "System" };

// The mode lives on <html data-mode> (set before paint by layout.tsx) and in localStorage.
function subscribe(onChange: () => void) {
  const obs = new MutationObserver(onChange);
  obs.observe(document.documentElement, { attributes: true, attributeFilter: ["data-mode"] });
  return () => obs.disconnect();
}
function current(): Mode {
  const m = document.documentElement.dataset.mode as Mode;
  return MODES.includes(m) ? m : "system";
}
function setMode(m: Mode) {
  document.documentElement.dataset.mode = m;
  try {
    localStorage.setItem("mode", m);
  } catch {
    /* private mode: the choice lasts for this page only */
  }
}

/** The current mode; null during server render and hydration (the server cannot know it). */
export function useMode(): Mode | null {
  return useSyncExternalStore(subscribe, current, () => null);
}

/** Three-way segmented switch for the navigation rail. */
export function ThemeSwitch() {
  const mode = useMode();
  return (
    <div role="radiogroup" aria-label="Colour mode" className="flex rounded-full bg-black/25 p-1 shadow-[inset_1px_2px_5px_rgb(0_0_0/0.4),inset_0_-1px_0_rgb(255_255_255/0.05)]">
      {MODES.map((m) => {
        const Icon = ICON[m];
        const on = mode === m;
        return (
          <button
            key={m}
            role="radio"
            aria-checked={on}
            onClick={() => setMode(m)}
            title={LABEL[m]}
            className={`relative flex flex-1 cursor-pointer items-center justify-center gap-1.5 rounded-full py-1.5 text-[11px] font-semibold transition-colors ${
              on ? "text-[#1f1e1c]" : "text-[#f7f5f1]/60 hover:text-[#f7f5f1]"
            }`}
          >
            {on && (
              <motion.span
                layoutId="mode-pill"
                transition={{ type: "spring", stiffness: 420, damping: 32 }}
                className="rail-pill absolute inset-0 rounded-full"
              />
            )}
            <Icon className="relative z-10 h-3.5 w-3.5" />
            <span className="relative z-10">{LABEL[m]}</span>
          </button>
        );
      })}
    </div>
  );
}

/** Round button that cycles light → dark → system (phone top bar). */
export function ThemeButton() {
  const mode = useMode() ?? "system";
  const next = MODES[(MODES.indexOf(mode) + 1) % MODES.length];
  const Icon = ICON[mode];
  const label = `${LABEL[mode]} mode · switch to ${LABEL[next].toLowerCase()}`;
  return (
    <button onClick={() => setMode(next)} aria-label={label} title={label} className="btn-round">
      <motion.span key={mode} initial={{ rotate: -90, opacity: 0 }} animate={{ rotate: 0, opacity: 1 }} transition={{ duration: 0.25 }}>
        <Icon className="h-4 w-4" />
      </motion.span>
    </button>
  );
}
