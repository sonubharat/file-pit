import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "PDF Compressor — Local & Private",
  description:
    "Privacy-focused local PDF compression. Shrink image-heavy and text-heavy PDFs while preserving selectable text and fonts.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="min-h-screen bg-[#fafafa] text-[#111111] font-sans selection:bg-neutral-900 selection:text-white">
        {children}
      </body>
    </html>
  );
}
