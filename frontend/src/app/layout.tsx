import type { Metadata } from "next";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — AI Food Ordering over MCP",
  description:
    "Order food across 6 Indian cities with strict code-enforced diet & allergen guardrails over MCP.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="bg-[#0F1115] text-slate-100 antialiased selection:bg-[#FC8019]/30 selection:text-white">
        {children}
      </body>
    </html>
  );
}
