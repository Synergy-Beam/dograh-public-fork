"use client";

import { ArrowLeft, LogOut, User, Users } from "lucide-react";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import React from "react";

import { BrandLogo } from "@/components/BrandLogo";
import ThemeToggle from "@/components/ThemeSwitcher";
import { Button } from "@/components/ui/button";
import {
  Sidebar,
  SidebarContent,
  SidebarFooter,
  SidebarGroup,
  SidebarGroupLabel,
  SidebarHeader,
  SidebarMenu,
  SidebarMenuButton,
  SidebarMenuItem,
} from "@/components/ui/sidebar";
import { useAppConfig } from "@/context/AppConfigContext";
import { useOrgConfig } from "@/context/OrgConfigContext";
import { useAuth } from "@/lib/auth";
import { cn } from "@/lib/utils";

/** Where "Back Workflow" returns to. The main app's default landing page. */
export const BACK_TO_APP_HREF = "/overview";

type AccountNavItem = {
  title: string;
  url: string;
  icon: typeof User;
  /** Global admin only. */
  adminOnly?: boolean;
};

// "Profile" per the design, even though the page it opens is headed "My Profile".
const ACCOUNT_NAV_ITEMS: AccountNavItem[] = [
  { title: "Profile", url: "/account/profile", icon: User },
  // User Management is deliberately not adminOnly: every organization user may
  // view, create and edit their organization's users (backed by /user/users).
  { title: "User Management", url: "/account/users", icon: Users },
];

export function AccountSidebar() {
  const pathname = usePathname();
  const router = useRouter();
  const { logout } = useAuth();
  const { isSuperuser } = useOrgConfig();
  const { config } = useAppConfig();

  const visibleItems = ACCOUNT_NAV_ITEMS.filter(
    (item) => !item.adminOnly || isSuperuser
  );

  return (
    <Sidebar variant="floating" className="app-sidebar-dock py-4">
      <SidebarHeader className="px-2 py-3 notranslate" translate="no">
        {/*
          Logo and version, matching the main sidebar's header — the design keeps
          this row on the account screens too. The version comes from
          AppConfigContext, the same source AppSidebar reads, so the two can never
          disagree.
        */}
        <div className="mb-3 flex items-center gap-2 px-1">
          <Link href="/" className="notranslate flex items-center gap-2" translate="no">
            <BrandLogo mark className="h-6" />
            {config?.uiVersion && (
              <span
                className="notranslate text-xs font-normal text-muted-foreground"
                translate="no"
              >
                v{config.uiVersion}
              </span>
            )}
          </Link>
        </div>

        {/* A filled button in the design, not a quiet ghost row. */}
        <Button
          className="h-10 w-full justify-center gap-2 rounded-lg text-sm font-medium"
          onClick={() => router.push(BACK_TO_APP_HREF)}
        >
          <ArrowLeft className="h-4 w-4 shrink-0" />
          Back Workflow
        </Button>
      </SidebarHeader>

      <SidebarContent>
        <SidebarGroup>
          <SidebarGroupLabel>Account Settings</SidebarGroupLabel>
          <SidebarMenu>
            {visibleItems.map((item) => {
              const isActive = pathname.startsWith(item.url);
              return (
                <SidebarMenuItem key={item.url}>
                  <SidebarMenuButton
                    asChild
                    isActive={isActive}
                    className={cn(
                      "relative",
                      isActive &&
                        "bg-cta/15 before:absolute before:left-0 before:top-1/2 before:h-5 before:w-0.5 before:-translate-y-1/2 before:rounded-full before:bg-cta"
                    )}
                  >
                    <Link href={item.url} className="notranslate" translate="no">
                      <item.icon className="h-4 w-4 shrink-0" />
                      <span>{item.title}</span>
                    </Link>
                  </SidebarMenuButton>
                </SidebarMenuItem>
              );
            })}
          </SidebarMenu>
        </SidebarGroup>
      </SidebarContent>

      <SidebarFooter className="p-3 notranslate" translate="no">
        <Button
          variant="ghost"
          className="h-8 w-full justify-start gap-2 px-2 text-sm font-normal"
          onClick={() => logout()}
        >
          <LogOut className="h-4 w-4 shrink-0" />
          Sign out
        </Button>
        {/*
          Icon only and centred on its own row below Sign out, which is how both
          the design and the main sidebar place it. It was left-aligned here
          because the wrapper only carried padding, with nothing centring it.
        */}
        <div className="mt-1 flex justify-center">
          <div className="notranslate" translate="no">
            <ThemeToggle className="rounded-full hover:bg-accent hover:text-accent-foreground" />
          </div>
        </div>
      </SidebarFooter>
    </Sidebar>
  );
}
