import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api } from "./api";
import { HAUSA } from "./hausa";

export type Lang = "en" | "ha";
const KEY = "jagric_lang";

function initialLang(): Lang {
  try {
    const saved = localStorage.getItem(KEY);
    if (saved === "ha" || saved === "en") return saved;
  } catch {
    /* storage blocked */
  }
  return "en";
}

type Ctx = {
  lang: Lang;
  setLang: (lang: Lang) => void;
  t: (english: string) => string;
  /** Hausa for a text if we have it, otherwise undefined. Used by the screen translator. */
  lookup: (english: string) => string | undefined;
  /** Ask the server again for corrected wording (after a reviewer saves a change). */
  reloadWording: () => void;
  /** Changes whenever the wording changes, so screens re-translate. */
  wordingVersion: number;
};
const I18nContext = createContext<Ctx>({
  lang: "en", setLang: () => undefined, t: (s) => s, lookup: () => undefined, reloadWording: () => undefined, wordingVersion: 0,
});

/** English text is the key. A missing Hausa entry falls back to the English text, so nothing ever shows blank. */
export function I18nProvider({ children }: { children: ReactNode }) {
  const [lang, setLangState] = useState<Lang>(initialLang);
  const setLang = useCallback((next: Lang) => {
    setLangState(next);
    try {
      localStorage.setItem(KEY, next);
    } catch {
      /* ignore */
    }
  }, []);
  // Wording corrected by a Hausa-speaking reviewer wins over the text built into the app.
  const [overrides, setOverrides] = useState<Record<string, string>>({});
  const [wordingVersion, setWordingVersion] = useState(0);
  const [reloads, setReloads] = useState(0);
  const reloadWording = useCallback(() => setReloads((n) => n + 1), []);
  useEffect(() => {
    document.documentElement.lang = lang === "ha" ? "ha" : "en";
  }, [lang]);
  useEffect(() => {
    if (lang !== "ha") return;
    let cancelled = false;
    api.publicGet<{ overrides: Record<string, string> }>("/i18n/hausa")
      .then((data) => {
        if (cancelled) return;
        setOverrides(data.overrides ?? {});
        setWordingVersion((n) => n + 1);
      })
      .catch(() => undefined); // the built-in Hausa still works without it
    return () => {
      cancelled = true;
    };
  }, [lang, reloads]);
  const value = useMemo<Ctx>(() => {
    const lookup = (english: string) => overrides[english] ?? HAUSA[english];
    return {
      lang,
      setLang,
      t: (english: string) => (lang === "ha" ? lookup(english) ?? english : english),
      lookup,
      reloadWording,
      wordingVersion,
    };
  }, [lang, setLang, overrides, reloadWording, wordingVersion]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
export const useT = () => useContext(I18nContext).t;
