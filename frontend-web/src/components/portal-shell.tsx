"use client";
import React, { createContext, useContext, useEffect, useState } from "react";
import Link from "next/link";
import { Globe, LogOut, Moon, Sun } from "lucide-react";
import { clearWebTokens, getWebToken, WEB_LANG_KEY, webFetch } from "@/lib/api";
import { type Lang, tr as translate } from "@/lib/i18n";
import { LanguageSwitcher } from "./language-switcher";

// eslint-disable-next-line @typescript-eslint/no-explicit-any
type StorefrontData = Record<string, any>;

interface PortalCtx {
  lang: Lang;
  setLang: (l: Lang) => void;
  tr: (k: string) => string;
  storefront: StorefrontData | null;
  signedIn: boolean;
  signOut: () => void;
}

const Ctx = createContext<PortalCtx>({
  lang: "en", setLang: () => {}, tr: (k) => k, storefront: null, signedIn: false, signOut: () => {},
});

export const usePortal = () => useContext(Ctx);

export function PortalShell({ children }: { children: React.ReactNode }) {
  const [lang, setLangState] = useState<Lang>("en");
  const [dark, setDark] = useState(false);
  const [signedIn, setSignedIn] = useState(false);
  const [storefront, setStorefront] = useState<StorefrontData | null>(null);

  useEffect(() => {
    const cookieMatch = document.cookie.match(/(?:^|;\s*)ims_web_locale=(en|km|zh)/);
    const saved = cookieMatch?.[1] || localStorage.getItem(WEB_LANG_KEY);
    if (saved === "km" || saved === "en" || saved === "zh") setLangState(saved);
    setSignedIn(Boolean(getWebToken()));
    setDark(document.documentElement.classList.contains("dark"));
    webFetch<StorefrontData>("/public/storefront").then(setStorefront).catch(() => {});
  }, []);

  const setLang = (l: Lang) => {
    setLangState(l);
    localStorage.setItem(WEB_LANG_KEY, l);
  };

  const toggleTheme = () => {
    const next = !dark;
    setDark(next);
    document.documentElement.classList.toggle("dark", next);
    localStorage.setItem("ims_web_theme", next ? "dark" : "light");
  };

  const signOut = () => {
    clearWebTokens();
    setSignedIn(false);
    window.location.href = "/portal";
  };

  const tr = (k: string) => translate(k, lang);
  const op = storefront?.operator;

  return (
    <Ctx.Provider value={{ lang, setLang, tr, storefront, signedIn, signOut }}>
      <div className="flex min-h-screen flex-col bg-background text-foreground">
        <header className="sticky top-0 z-40 border-b border-border bg-card/95 backdrop-blur">
          <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-4">
            <Link href="/" className="flex items-center gap-2 whitespace-nowrap font-semibold">
              <Globe className="h-5 w-5 text-primary" />
              <span className="khmer-safe">{lang === "km" && op?.name_km ? op.name_km : op?.name_en || tr("Installment Portal")}</span>
            </Link>
            <nav className="flex items-center gap-2">
              <Link href="/" className="whitespace-nowrap rounded-lg px-3 py-1.5 text-sm hover:bg-accent khmer-safe">{tr("Catalogue")}</Link>
              <Link href="/portal" className="whitespace-nowrap rounded-lg bg-primary px-3 py-1.5 text-sm font-medium text-primary-foreground hover:opacity-90 khmer-safe">{tr("My Portal")}</Link>
              <LanguageSwitcher lang={lang} onChange={setLang} />
              <button type="button" onClick={toggleTheme} className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border border-border hover:bg-accent" aria-label="Toggle theme">
                {dark ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
              </button>
              {signedIn && (
                <button type="button" onClick={signOut} className="flex h-9 items-center gap-1.5 whitespace-nowrap rounded-lg border border-border px-2.5 text-xs hover:bg-accent khmer-safe">
                  <LogOut className="h-3.5 w-3.5" /> {tr("Sign Out")}
                </button>
              )}
            </nav>
          </div>
        </header>
        <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-6">{children}</main>
        <footer className="border-t border-border bg-card py-6 text-xs text-muted-foreground">
          <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-4 px-4">
            <div className="khmer-safe">
              <span className="font-medium text-foreground">{op?.name_en || "IMS"}</span>
              {op?.address ? ` · ${op.address}` : ""}
            </div>
            <div className="flex gap-4">
              {op?.phone && <span>{tr("Contact")}: {op.phone}</span>}
              {op?.email && <span>{op.email}</span>}
            </div>
          </div>
        </footer>
      </div>
    </Ctx.Provider>
  );
}
