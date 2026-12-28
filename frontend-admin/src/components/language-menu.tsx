"use client";

import React, { useCallback, useRef, useState } from "react";
import { Check, ChevronDown } from "lucide-react";
import { useAuth } from "@/components/auth-provider";
import { useDismissPopover } from "@/components/ui";
import { LANGUAGES } from "@/lib/i18n";

function Flag({ code }: { code: string }) {
  if (code === "km") {
    return (
      <svg viewBox="0 0 24 16" className="h-3.5 w-5 shrink-0 rounded-[2px] border border-border/40" aria-hidden="true">
        <rect width="24" height="16" fill="#032EA1" />
        <rect y="4" width="24" height="8" fill="#E00025" />
        <path d="M8 11V8.5L9.5 7.5V6.5L12 5L14.5 6.5V7.5L16 8.5V11H8Z" fill="#fff" />
      </svg>
    );
  }
  if (code === "zh") {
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

/** Dropdown to choose the language of the screens. Every language names itself, so anyone can find their own. */
export function LanguageMenu({ className = "", align = "right" }: { className?: string; align?: "left" | "right" }) {
  const { lang, setLang, tr } = useAuth();
  const [open, setOpen] = useState(false);
  const trigger = useRef<HTMLButtonElement | null>(null);
  const box = useDismissPopover(open, useCallback(() => setOpen(false), []));
  const current = LANGUAGES.find((l) => l.code === lang) || LANGUAGES[0];

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (e.key !== "ArrowDown" && e.key !== "ArrowUp") return;
    e.preventDefault();
    if (!open) return setOpen(true);
    const items = Array.from(box.current?.querySelectorAll<HTMLButtonElement>("[role=menuitemradio]") || []);
    const step = e.key === "ArrowDown" ? 1 : -1;
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    items[(at + step + items.length) % items.length]?.focus();
  };

  return (
    <div ref={box} onKeyDown={onKeyDown} className={`relative ${className}`}>
      <button
        ref={trigger}
        type="button"
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={`${tr("Language")}: ${current.name}`}
        onClick={() => setOpen((v) => !v)}
        className="khmer-safe inline-flex h-10 items-center gap-2 rounded-full border border-border bg-card px-3 text-xs font-medium text-foreground shadow-[0_1px_2px_0_rgb(0_0_0/0.04)] transition-colors hover:border-primary/40"
      >
        <Flag code={current.code} />
        <span lang={current.code}>{current.name}</span>
        <ChevronDown className={`size-3.5 text-muted-foreground transition-transform ${open ? "rotate-180" : ""}`} />
      </button>
      {open ? (
        <div role="menu" aria-label={tr("Language")} className={`absolute z-50 mt-2 w-44 ${align === "right" ? "right-0" : "left-0"} space-y-0.5 rounded-xl border border-border bg-popover p-1.5 text-popover-foreground shadow-xl`}>
          {LANGUAGES.map((l) => (
            <button
              key={l.code}
              type="button"
              role="menuitemradio"
              aria-checked={l.code === lang}
              lang={l.code}
              onClick={() => {
                setLang(l.code);
                setOpen(false);
                trigger.current?.focus();
              }}
              className={`khmer-safe flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-sm transition-colors ${
                l.code === lang ? "bg-accent font-semibold text-primary" : "hover:bg-muted/70"
              }`}
            >
              <span className="flex items-center gap-2"><Flag code={l.code} />{l.name}</span>
              {l.code === lang ? <Check className="size-3.5 shrink-0" /> : null}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  );
}
