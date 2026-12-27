import type { Metadata, Viewport } from "next";
import "@fontsource-variable/dm-sans";
import "@fontsource-variable/fraunces";
import "@fontsource-variable/fraunces/wght-italic.css";
import "./globals.css";

export const metadata: Metadata = {
  title: "Twiggy Genie — Your food assistant",
  icons: { icon: "/genie.svg" },
  description:
    "Find food, review your cart and track your order in English or Hinglish, by text or voice.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  interactiveWidget: "resizes-content",
  themeColor: "#faf8f3",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="bg-twiggy-cream font-sans text-twiggy-ink antialiased selection:bg-orange-200">
        {children}
      </body>
    </html>
  );
}
