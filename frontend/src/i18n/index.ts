import i18n from "i18next";
import { initReactI18next } from "react-i18next";

import en from "./en.json";
import gu from "./gu.json";
import hi from "./hi.json";
import mr from "./mr.json";

export const LANGUAGE_STORAGE_KEY = "msme_language";

export const UI_TRANSLATION_REVIEWED: Record<string, boolean> = {
  en: true,
  hi: false,
  gu: false,
  mr: false,
};

export type SupportedLanguage = "en" | "hi" | "gu" | "mr";

function getInitialLanguage(): SupportedLanguage {
  try {
    const saved = localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (saved === "en" || saved === "hi" || saved === "gu" || saved === "mr") {
      return saved;
    }
  } catch {
    // Ignore storage errors in restricted environments
  }
  return "en";
}

void i18n.use(initReactI18next).init({
  resources: {
    en: { translation: en },
    hi: { translation: hi },
    gu: { translation: gu },
    mr: { translation: mr },
  },
  lng: getInitialLanguage(),
  fallbackLng: "en",
  interpolation: {
    escapeValue: false,
  },
});

export function setAppLanguage(lang: SupportedLanguage): void {
  void i18n.changeLanguage(lang);
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, lang);
  } catch {
    // Ignore storage errors
  }
}

export default i18n;
