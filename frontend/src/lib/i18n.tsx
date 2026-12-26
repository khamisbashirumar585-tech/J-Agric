import { createContext, ReactNode, useCallback, useContext, useEffect, useMemo, useState } from "react";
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

type Ctx = { lang: Lang; setLang: (lang: Lang) => void; t: (english: string) => string };
const I18nContext = createContext<Ctx>({ lang: "en", setLang: () => undefined, t: (s) => s });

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
  useEffect(() => {
    document.documentElement.lang = lang === "ha" ? "ha" : "en";
  }, [lang]);
  const value = useMemo<Ctx>(() => ({
    lang,
    setLang,
    t: (english: string) => (lang === "ha" ? HAUSA[english] ?? english : english),
  }), [lang, setLang]);
  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export const useI18n = () => useContext(I18nContext);
export const useT = () => useContext(I18nContext).t;
