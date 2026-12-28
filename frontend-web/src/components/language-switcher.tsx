"use client";
import React, { useEffect, useRef, useState } from "react";
import { ChevronDown } from "lucide-react";
import type { Lang } from "@/lib/i18n";

function UKFlag() {
  return (
    <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] border border-border/40" aria-hidden="true">
      <rect width="24" height="16" fill="#012169" />
      <path d="M0 0L24 16M24 0L0 16" stroke="#fff" strokeWidth="3" />
      <path d="M0 0L24 16M24 0L0 16" stroke="#C8102E" strokeWidth="1.5" />
      <path d="M12 0V16M0 8H24" stroke="#fff" strokeWidth="5" />
      <path d="M12 0V16M0 8H24" stroke="#C8102E" strokeWidth="3" />
    </svg>
  );
}

function CambodiaFlag() {
  return (
    <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] border border-border/40" aria-hidden="true">
      <rect width="24" height="16" fill="#032EA1" />
      <rect y="4" width="24" height="8" fill="#E00025" />
      <path d="M8 11V8.5L9.5 7.5V6.5L12 5L14.5 6.5V7.5L16 8.5V11H8Z" fill="#fff" />
    </svg>
  );
}

function ChinaFlag() {
  return (
    <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] border border-border/40" aria-hidden="true">
      <rect width="24" height="16" fill="#DE2910" />
      <polygon points="5,2.2 5.7,4.3 7.9,4.3 6.1,5.6 6.8,7.7 5,6.4 3.2,7.7 3.9,5.6 2.1,4.3 4.3,4.3" fill="#FFDE00" />
      <circle cx="9.6" cy="2.6" r="0.7" fill="#FFDE00" />
      <circle cx="11" cy="4.2" r="0.7" fill="#FFDE00" />
      <circle cx="11" cy="6.4" r="0.7" fill="#FFDE00" />
      <circle cx="9.6" cy="8" r="0.7" fill="#FFDE00" />
    </svg>
  );
}

export function LanguageSwitcher({ lang, onChange }: { lang: Lang; onChange: (l: Lang) => void }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const FlagIcon = lang === "km" ? CambodiaFlag : lang === "zh" ? ChinaFlag : UKFlag;
  const label = lang === "km" ? "ខ្មែរ" : lang === "zh" ? "中文" : "EN";

  return (
    <div ref={ref} className="relative shrink-0">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        className="flex h-9 items-center gap-1.5 whitespace-nowrap rounded-lg border border-border bg-card px-2.5 text-xs font-medium hover:bg-accent"
      >
        <FlagIcon />
        <span>{label}</span>
        <ChevronDown className="h-3.5 w-3.5 opacity-70" />
      </button>
      {open && (
        <div className="absolute right-0 z-50 mt-1 w-40 rounded-lg border border-border bg-card p-1 shadow-lg">
          <button type="button" onClick={() => { onChange("en"); setOpen(false); }} className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs hover:bg-accent">
            <UKFlag /> <span>English</span>
          </button>
          <button type="button" onClick={() => { onChange("km"); setOpen(false); }} className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs hover:bg-accent khmer-safe">
            <CambodiaFlag /> <span>ខ្មែរ (Khmer)</span>
          </button>
          <button type="button" onClick={() => { onChange("zh"); setOpen(false); }} className="flex w-full items-center gap-2 rounded-md px-2.5 py-1.5 text-xs hover:bg-accent">
            <ChinaFlag /> <span>中文 (简体)</span>
          </button>
        </div>
      )}
    </div>
  );
}
