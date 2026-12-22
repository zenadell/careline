import type { Metadata } from "next";
import { Mulish, Instrument_Sans, Source_Code_Pro } from "next/font/google";
import "./globals.css";
import { MotionProvider } from "@/components/motion/Motion";
import { themeBootScript } from "@/components/theme/boot";

const mulish = Mulish({ variable: "--font-mulish", subsets: ["latin"], weight: ["700", "800"] });
const instrument = Instrument_Sans({ variable: "--font-instrument", subsets: ["latin"], weight: ["400", "500", "600"] });
const sourceCode = Source_Code_Pro({ variable: "--font-source-code", subsets: ["latin"], weight: ["500"] });

export const viewport = { viewportFit: "cover" as const };

export const metadata: Metadata = {
  title: "CareLine — Maternal follow-up platform",
  description: "AI-powered voice follow-up and early-warning platform for maternal healthcare.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" suppressHydrationWarning className={`${mulish.variable} ${instrument.variable} ${sourceCode.variable}`}>
      <head>
        <script dangerouslySetInnerHTML={{ __html: themeBootScript }} />
        {/* eslint-disable-next-line @next/next/no-page-custom-font */}
        <link
          rel="stylesheet"
          href="https://fonts.googleapis.com/css2?family=Material+Symbols+Outlined:wght,FILL@100..700,0..1&display=block"
        />
      </head>
      <body className="font-body bg-surface text-on-surface antialiased transition-colors duration-surface-enter">
        <MotionProvider>{children}</MotionProvider>
      </body>
    </html>
  );
}
