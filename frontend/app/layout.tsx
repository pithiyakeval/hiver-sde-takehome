import type { Metadata, Viewport } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Hiver Studio | AI support operations",
  description: "A workspace for reviewing evidence-backed support replies.",
};
export const viewport: Viewport = { width: "device-width", initialScale: 1 };

// Applies the saved theme before first paint, so the page never flashes the wrong colours.
const theme = `try{if(localStorage.getItem("hiver-theme")==="midnight")document.documentElement.dataset.theme="midnight"}catch{}`;

export default function RootLayout({ children }: Readonly<{ children: React.ReactNode }>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <head><script dangerouslySetInnerHTML={{ __html: theme }} /></head>
      <body>{children}</body>
    </html>
  );
}
