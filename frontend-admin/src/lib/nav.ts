// Navigation config — the ONLY file to edit when adding modules to the sidebar.
// Generated/maintained from the SRS "Screen Inventory and Application Sitemap" (Section 14.3)
// and "Navigation group" table. Labels are English source strings; Khmer comes from
// lib/locales/km.json via tr(). `module` must match a key in backend app/core/rbac.py MODULES.
import type { LucideIcon } from "lucide-react";
import { AlarmClock, Banknote, Bell, Building2, CalendarDays, ClipboardCheck, Coins, FileCheck2, FileSignature, FileSpreadsheet, Globe, Handshake, Landmark, LayoutDashboard, ListChecks, Package, Percent, PhoneCall, Plug, ReceiptText, RefreshCw, ScrollText, Settings, ShieldCheck, Undo2, UserCheck, Users, UsersRound, Vault } from "lucide-react";

export interface NavItem {
  href: string;
  label: string;
  icon: LucideIcon;
  module: string;
  /** Needed besides "view", for pages that are only about one kind of work. */
  action?: string;
}

export interface NavGroup {
  key: string;
  label: string;
  items: NavItem[];
}

export const NAV_GROUPS: NavGroup[] = [
  {
    key: "main",
    label: "Main",
    items: [{ href: "/", label: "Dashboard", icon: LayoutDashboard, module: "dashboard" }],
  },
  {
    key: "sales",
    label: "Sales",
    items: [
      { href: "/cus/list", label: "Customers", icon: UsersRound, module: "customers" },
      { href: "/cus/review", label: "Identity review", icon: UserCheck, module: "customers", action: "approve" },
      { href: "/pln/quotes", label: "Quotes", icon: Percent, module: "quotes" },
      { href: "/app/list", label: "Applications", icon: ClipboardCheck, module: "applications" },
      { href: "/ctr/list", label: "Agreements", icon: FileSignature, module: "contracts" },
      { href: "/ctr/review", label: "Deposit cases", icon: Handshake, module: "adjustments" },
    ],
  },
  {
    key: "collect",
    label: "Collection",
    items: [
      { href: "/pay/desk", label: "Cash desk", icon: Banknote, module: "payments", action: "create" },
      { href: "/fin/list", label: "Cash drawers", icon: Vault, module: "drawers" },
      { href: "/pay/list", label: "Payments & receipts", icon: ReceiptText, module: "payments" },
      { href: "/sch/list", label: "Due calendar", icon: CalendarDays, module: "schedules" },
      { href: "/arr/list", label: "Overdue agreements", icon: AlarmClock, module: "arrears" },
      { href: "/col/list", label: "Collections", icon: PhoneCall, module: "collections" },
    ],
  },
  {
    key: "finance",
    label: "Finance",
    items: [
      { href: "/pay/review", label: "Bank transfers", icon: ListChecks, module: "payments", action: "process" },
      { href: "/alc/list", label: "Credits & refunds", icon: Undo2, module: "adjustments" },
      { href: "/set/list", label: "Early payoff & closure", icon: FileCheck2, module: "settlements" },
      { href: "/amd/list", label: "Rescheduling & returns", icon: RefreshCw, module: "amendments" },
      { href: "/fin/review", label: "Finance control", icon: Landmark, module: "finance" },
      { href: "/ops/list", label: "Reports", icon: FileSpreadsheet, module: "reports" },
    ],
  },
  {
    key: "setup",
    label: "Set-up",
    items: [
      { href: "/sku/list", label: "Products & units", icon: Package, module: "products" },
      { href: "/pln/list", label: "Installment plans", icon: Coins, module: "plans" },
      { href: "/web/list", label: "Customer portal", icon: Globe, module: "portal" },
      { href: "/ops/integrations", label: "Integrations", icon: Plug, module: "integrations" },
      { href: "/org/list", label: "Organisation", icon: Building2, module: "org" },
    ],
  },
  // __MODULE_NAV_GROUPS__  (insert one group per SRS navigation group here)
  {
    key: "admin",
    label: "Administration",
    items: [
      { href: "/users", label: "Users & Roles", icon: Users, module: "users" },
      { href: "/audit-logs", label: "Audit Log", icon: ScrollText, module: "settings" },
      { href: "/notifications", label: "Notifications", icon: Bell, module: "notifications" },
      { href: "/settings", label: "Settings", icon: Settings, module: "settings" },
    ],
  },
];

// Quick-create menu in the top bar. Pages open their create modal when `?create=1` is present.
export const QUICK_ACTIONS: { href: string; label: string; module: string }[] = [
  { href: "/cus/list?create=1", label: "New customer", module: "customers" },
  { href: "/pln/quotes?create=1", label: "New quote", module: "quotes" },
  { href: "/users?create=1", label: "New User", module: "users" },
];

// Global search (Ctrl+K): a query starting with a document prefix jumps to that list page.
export const SEARCH_PREFIX_ROUTES: { prefix: string; href: string }[] = [
  { prefix: "CUS-", href: "/cus/list" },
  { prefix: "-CTR-", href: "/ctr/list" },
  { prefix: "-APP-", href: "/app/list" },
  { prefix: "-QTE-", href: "/pln/quotes" },
  { prefix: "-RCT-", href: "/pay/list" },
  { prefix: "-PAY-", href: "/pay/list" },
];
// Fallback list page for free-text searches.
export const SEARCH_FALLBACK_ROUTE = "/ctr/list";

export const ROLE_BADGE_ICON = ShieldCheck;
