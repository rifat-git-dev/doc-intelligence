"use client";

// Navigation: a matte obsidian rail on desktop, a raised top bar plus an obsidian dock on phones.
// The active item is a raised ivory pill that springs between items.
import Link from "next/link";
import { usePathname } from "next/navigation";
import { motion } from "framer-motion";
import { ClipboardCheck, FileStack, GitCompareArrows, LayoutDashboard, Search, Sparkles, UploadCloud } from "lucide-react";
import { useApi } from "@/lib/api";
import type { Stats } from "@/lib/types";
import { ThemeButton, ThemeSwitch } from "./ThemeToggle";

const NAV = [
  { href: "/", label: "Overview", short: "Home", icon: LayoutDashboard },
  { href: "/upload", label: "Upload", short: "Upload", icon: UploadCloud },
  { href: "/documents", label: "Documents", short: "Docs", icon: FileStack },
  { href: "/review", label: "Review queue", short: "Review", icon: ClipboardCheck, badge: true },
  { href: "/search", label: "Search", short: "Search", icon: Search },
  { href: "/verify", label: "Cross-verify", short: "Verify", icon: GitCompareArrows },
];

const SPRING = { type: "spring", stiffness: 380, damping: 30 } as const;

export function Mark({ className = "h-9 w-9", tone = "auto" }: { className?: string; tone?: "auto" | "light" }) {
  return (
    <span className={`inline-flex shrink-0 items-center justify-center ${className}`}>
      {/* eslint-disable @next/next/no-img-element -- tiny static logo, no optimisation needed */}
      {tone === "light" ? (
        <img src="/logo-mark-light.png" alt="" className="h-full w-full object-contain" />
      ) : (
        <>
          <img src="/logo-mark.png" alt="" className="mark-day h-full w-full object-contain" />
          <img src="/logo-mark-light.png" alt="" className="mark-night h-full w-full object-contain" />
        </>
      )}
      {/* eslint-enable @next/next/no-img-element */}
    </span>
  );
}

function isActive(href: string, path: string) {
  return href === "/" ? path === "/" : path.startsWith(href);
}

export function Sidebar() {
  const pathname = usePathname();
  const { data: stats } = useApi<Stats>("/stats", { interval: 8000 });
  const reviewCount = stats?.invoices_needing_review ?? 0;
  const llm = stats?.llm_enabled;
  const provider = stats?.llm_provider === "gemini" ? "Gemini" : null;

  return (
    <>
      {/* Phone: frosted top bar */}
      <header className="surface-raised fixed inset-x-3 top-3 z-30 flex items-center justify-between rounded-full border border-line py-1.5 pl-2 pr-1.5 md:hidden">
        <Link href="/" className="flex items-center gap-2">
          <Mark className="h-8 w-8" />
          <span className="text-[15px] font-bold tracking-tight text-ink">Doc<span className="text-brand">Intel</span></span>
        </Link>
        <div className="flex items-center gap-1.5">
          <span
            className={`hidden items-center gap-1.5 rounded-full px-2.5 py-1 text-[11px] font-semibold min-[380px]:inline-flex ${llm ? "bg-ok-soft text-ok" : "bg-warn-soft text-warn"}`}
          >
            <span className="h-1.5 w-1.5 rounded-full bg-current" />
            {llm ? (provider ?? "AI on") : "Rules"}
          </span>
          <ThemeButton />
        </div>
      </header>

      {/* Phone: capsule tab bar */}
      <nav
        aria-label="Main"
        className="surface-dark-pill fixed inset-x-3 bottom-3 z-30 flex gap-0.5 rounded-full p-1.5 md:hidden"
      >
        {NAV.map(({ href, short, label, icon: Icon, badge }) => {
          const active = isActive(href, pathname);
          return (
            <Link
              key={href}
              href={href}
              aria-label={label}
              aria-current={active ? "page" : undefined}
              className={`relative flex h-12 min-w-0 flex-1 flex-col items-center justify-center gap-0.5 rounded-full text-[10px] font-semibold ${
                active ? "text-[#1f1e1c]" : "text-[#f7f5f1]/65"
              }`}
            >
              {active && <motion.span layoutId="bar-pill" transition={SPRING} className="rail-pill absolute inset-0 rounded-full" />}
              <Icon className="relative z-10 h-[18px] w-[18px]" />
              <span className="relative z-10 w-full truncate px-0.5 text-center">{short}</span>
              {badge && reviewCount > 0 && (
                <span className="num absolute right-[18%] top-1 z-10 min-w-4 rounded-full bg-accent px-1 text-center text-[9px] font-bold leading-4 text-white">
                  {reviewCount}
                </span>
              )}
            </Link>
          );
        })}
      </nav>

      {/* Desktop: floating rail */}
      <aside className="surface-dark-pill sticky top-[calc(var(--frame-pad)+0.75rem)] hidden h-[calc(100vh-2*var(--frame-pad)-1.5rem)] w-60 shrink-0 flex-col overflow-hidden rounded-[26px] px-3.5 py-6 md:flex">

        <Link href="/" className="relative flex items-center gap-3 px-2">
          <Mark tone="light" />
          <div className="leading-tight">
            <div className="text-lg font-bold tracking-tight">
              Doc<span className="text-[#6f9bff]">Intel</span>
            </div>
          </div>
        </Link>

        <div className="relative mt-8" />
        <nav className="relative flex flex-col gap-1" aria-label="Main">
          {NAV.map(({ href, label, icon: Icon, badge }) => {
            const active = isActive(href, pathname);
            return (
              <Link
                key={href}
                href={href}
                aria-current={active ? "page" : undefined}
                className={`group relative flex items-center gap-3 rounded-full px-3.5 py-2.5 text-[13.5px] font-semibold transition-colors ${
                  active ? "text-[#1f1e1c]" : "text-[#f7f5f1]/70 hover:bg-white/[0.06] hover:text-[#f7f5f1]"
                }`}
              >
                {active && <motion.span layoutId="rail-pill" transition={SPRING} className="rail-pill absolute inset-0 rounded-full" />}
                <Icon className="relative z-10 h-[18px] w-[18px] shrink-0" strokeWidth={1.9} />
                <span className="relative z-10">{label}</span>
                {badge && reviewCount > 0 && (
                  <span
                    className={`num relative z-10 ml-auto rounded-full px-2 py-0.5 text-[11px] font-bold bg-accent text-white`}
                  >
                    {reviewCount}
                  </span>
                )}
              </Link>
            );
          })}
        </nav>

        <div className="relative mt-auto space-y-3">
          <div className="rounded-2xl bg-black/20 p-3.5 shadow-[inset_1px_2px_5px_rgb(0_0_0/0.35),inset_0_-1px_0_rgb(255_255_255/0.05)]">
            <div className="flex items-center gap-2.5">
              <span className={`flex h-8 w-8 items-center justify-center rounded-xl ${llm ? "bg-emerald-400/15 text-emerald-300" : "bg-amber-400/15 text-amber-300"}`}>
                <Sparkles className="h-4 w-4" />
              </span>
              <div className="min-w-0">
                <div className="flex items-center gap-1.5 text-[13px] font-semibold">
                  {llm ? "AI extraction on" : "Rule-based mode"}
                  <span className={`h-1.5 w-1.5 animate-pulse rounded-full ${llm ? "bg-emerald-400" : "bg-amber-400"}`} />
                </div>
                <div className="text-[11px] text-[#f7f5f1]/60">{llm ? `${provider ?? "Model"} + validation rules` : "Add a Gemini key to enable AI"}</div>
              </div>
            </div>
          </div>
          <ThemeSwitch />
        </div>
      </aside>
    </>
  );
}
