/**
 * The Account Settings sidebar.
 *
 * User Management is open to every organization user — it is backed by the
 * org-scoped /user/users endpoints, not the global-admin /superuser ones — so
 * the item shows regardless of role.
 *
 * The shadcn primitives are flattened to plain elements — the component under
 * test is the nav list, not the sidebar chrome.
 */
import { render, screen } from "@testing-library/react";
import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AccountSidebar, BACK_TO_APP_HREF } from "../AccountSidebar";

const { useAuthMock, useOrgConfigMock, pushMock, logoutMock } = vi.hoisted(() => ({
  useAuthMock: vi.fn(),
  useOrgConfigMock: vi.fn(),
  pushMock: vi.fn(),
  logoutMock: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/account/profile",
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/lib/auth", () => ({ useAuth: useAuthMock }));
vi.mock("@/context/OrgConfigContext", () => ({ useOrgConfig: useOrgConfigMock }));
vi.mock("@/context/AppConfigContext", () => ({
  useAppConfig: () => ({ config: { uiVersion: "1.42.0", apiVersion: "1.42.0" } }),
}));
vi.mock("@/components/BrandLogo", () => ({ BrandLogo: () => <span>logo</span> }));
vi.mock("@/components/ThemeSwitcher", () => ({
  default: () => <button type="button">Dark Mode</button>,
}));

vi.mock("@/components/ui/sidebar", () => {
  const Pass = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return {
    Sidebar: Pass,
    SidebarContent: Pass,
    SidebarFooter: Pass,
    SidebarGroup: Pass,
    SidebarGroupLabel: Pass,
    SidebarHeader: Pass,
    SidebarMenu: Pass,
    SidebarMenuButton: ({ children }: { children?: React.ReactNode }) => <div>{children}</div>,
    SidebarMenuItem: Pass,
  };
});

function setup({ isSuperuser = false } = {}) {
  useAuthMock.mockReturnValue({ logout: logoutMock });
  useOrgConfigMock.mockReturnValue({ isSuperuser, profile: null, loading: false });
  return render(<AccountSidebar />);
}

describe("AccountSidebar", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the section, My Profile, Back Workflow, Sign out and the theme toggle", () => {
    setup();

    expect(screen.getByText("Account Settings")).toBeDefined();
    expect(screen.getByText("Profile")).toBeDefined();
    expect(screen.getByText("Back Workflow")).toBeDefined();
    expect(screen.getByText("Sign out")).toBeDefined();
    expect(screen.getByText("Dark Mode")).toBeDefined();
  });

  it("shows the build version, as the main sidebar does", () => {
    setup();

    expect(screen.getByText("v1.42.0")).toBeDefined();
  });

  it("shows User Management to a non-admin", () => {
    setup({ isSuperuser: false });

    expect(screen.getByText("User Management")).toBeDefined();
  });

  it("shows User Management to a global admin", () => {
    setup({ isSuperuser: true });

    expect(screen.getByText("User Management")).toBeDefined();
  });

  it("links My Profile and User Management at their routes", () => {
    setup({ isSuperuser: false });

    expect(screen.getByText("Profile").closest("a")?.getAttribute("href")).toBe(
      "/account/profile"
    );
    expect(screen.getByText("User Management").closest("a")?.getAttribute("href")).toBe(
      "/account/users"
    );
  });

  it("returns to the main app from Back Workflow", () => {
    setup();

    screen.getByText("Back Workflow").click();

    expect(pushMock).toHaveBeenCalledWith(BACK_TO_APP_HREF);
  });

  it("signs out from the footer", () => {
    setup();

    screen.getByText("Sign out").click();

    expect(logoutMock).toHaveBeenCalled();
  });
});
