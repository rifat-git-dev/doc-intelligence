import type { Metadata, Viewport } from "next";
import { Suspense } from "react";
import { IBM_Plex_Sans } from "next/font/google";
import { Sidebar } from "@/components/Sidebar";
import { ToastProvider } from "@/components/Toast";
import "./globals.css";

const ui = IBM_Plex_Sans({ subsets: ["latin"], weight: ["400", "500", "600", "700"], variable: "--font-ui" });

export const metadata: Metadata = {
  title: { default: "DocIntel", template: "%s · DocIntel" },
  description: "Invoice and document intelligence: extraction, validation and search.",
};

export const viewport: Viewport = {
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#dbd5cc" },
    { media: "(prefers-color-scheme: dark)", color: "#0f0e0d" },
  ],
};

// Applies the saved light/dark choice before first paint, so the page never flashes the wrong mode.
const MODE_SCRIPT = `try{var m=localStorage.getItem("mode");if(m!=="light"&&m!=="dark")m="system";document.documentElement.dataset.mode=m}catch(e){}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" data-mode="system" suppressHydrationWarning className={`${ui.variable}`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: MODE_SCRIPT }} />
      </head>
      <body className="min-h-screen">
        <ToastProvider>
          {/* Warm stone backdrop; on desktop the app sits on it as one rounded sheet. */}
          <div className="min-h-screen md:p-[var(--frame-pad)]">
            <div className="surface-sheet flex min-h-screen md:min-h-[calc(100vh-2*var(--frame-pad))] md:gap-2 md:rounded-[32px] md:p-3">
              <Suspense fallback={<aside className="surface-dark-pill sticky hidden h-[calc(100vh-2*var(--frame-pad)-1.5rem)] w-60 shrink-0 rounded-[26px] md:block" />}>
                <Sidebar />
              </Suspense>
              <main className="min-w-0 flex-1 px-4 pb-28 pt-20 md:px-6 md:pb-12 md:pt-5 lg:px-8">{children}</main>
            </div>
          </div>
        </ToastProvider>
      </body>
    </html>
  );
}
