import type { Metadata } from "next";
import "./globals.css";
import { AuthProvider } from "@/components/AuthContext";
import { AppShell } from "@/components/AppShell";

export const metadata: Metadata = {
  title: "VendorGate Ops — B2B Vendor Onboarding & Compliance Platform",
  description:
    "Automated B2B vendor onboarding platform with deterministic policy gates, multimodal document verification, HITL compliance review, and external vendor self-service portals.",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <body className="antialiased font-sans">
        <AuthProvider>
          <AppShell>{children}</AppShell>
        </AuthProvider>
      </body>
    </html>
  );
}
