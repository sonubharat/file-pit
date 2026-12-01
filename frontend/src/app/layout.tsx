import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Local File Compressor — Private & Offline",
  description:
    "Privacy-focused local compression for PDFs, images, videos, audio, documents, and fonts.",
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
