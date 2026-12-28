import type { Metadata } from "next";
import React from "react";
import "./globals.css";
import { PortalShell } from "@/components/portal-shell";

export const metadata: Metadata = {
  title: "IMS Customer Portal",
  description: "Self-service installment portal, transparent plans, KHQR payments and statements",
};

const PREPAINT = `(function(){try{if(localStorage.getItem('ims_web_theme')==='dark')document.documentElement.classList.add('dark');}catch(e){}})();`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: PREPAINT }} />
      </head>
      <body className="antialiased">
        <PortalShell>{children}</PortalShell>
      </body>
    </html>
  );
}
