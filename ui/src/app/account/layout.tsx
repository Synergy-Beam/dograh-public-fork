"use client";

import type { ReactNode } from "react";

import { AccountSidebar } from "@/components/layout/AccountSidebar";
import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar";

/**
 * Account Settings has its own sidebar, so /account is excluded from the global
 * one in AppLayout.
 *
 * SidebarProvider is rendered unconditionally, matching AppLayout: the component
 * tree shape has to stay stable across route changes or React trips over hook
 * ordering during navigation.
 */
export default function AccountLayout({ children }: { children: ReactNode }) {
    return (
        <SidebarProvider defaultOpen>
            <div className="flex min-h-screen w-full">
                <AccountSidebar />
                <SidebarInset className="flex-1">
                    <main className="app-surface flex-1">{children}</main>
                </SidebarInset>
            </div>
        </SidebarProvider>
    );
}
