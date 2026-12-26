import { useCallback, useEffect, useState } from "react";

export type Theme = "dark" | "light";
const THEME_KEY = "jagric_theme";
const MOTION_KEY = "jagric_motion";
const COLORS: Record<Theme, string> = { dark: "#091a1f", light: "#e9f1eb" };

function read(key: string): string | null {
  try {
    return localStorage.getItem(key);
  } catch {
    return null;
  }
}
function write(key: string, value: string) {
  try {
    localStorage.setItem(key, value);
  } catch {
    /* storage blocked: the choice lasts until the page is closed */
  }
}

export function applyTheme(theme: Theme) {
  const root = document.documentElement;
  if (theme === "light") root.setAttribute("data-theme", "light");
  else root.removeAttribute("data-theme");
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", COLORS[theme]);
}

export function applyMotion(on: boolean) {
  const root = document.documentElement;
  if (on) root.removeAttribute("data-motion");
  else root.setAttribute("data-motion", "off");
}

/** Run once at start-up (the single-file build has no theme-init.js, so this covers it too). */
export function initLook() {
  applyTheme(read(THEME_KEY) === "light" ? "light" : "dark");
  applyMotion(read(MOTION_KEY) !== "off");
}

export function useTheme() {
  const [theme, setTheme] = useState<Theme>(() => (document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark"));
  const toggle = useCallback(() => {
    setTheme((current) => {
      const next: Theme = current === "dark" ? "light" : "dark";
      applyTheme(next);
      write(THEME_KEY, next);
      return next;
    });
  }, []);
  return { theme, toggle };
}

export function useMotion() {
  const [on, setOn] = useState(() => document.documentElement.getAttribute("data-motion") !== "off");
  useEffect(() => applyMotion(on), [on]);
  const toggle = useCallback(() => {
    setOn((current) => {
      write(MOTION_KEY, current ? "off" : "on");
      return !current;
    });
  }, []);
  return { on, toggle };
}
