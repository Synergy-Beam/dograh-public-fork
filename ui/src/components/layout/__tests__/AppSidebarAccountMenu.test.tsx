/**
 * The account popover in the sidebar footer.
 *
 * What matters here is which entries appear, and for whom. Platform Settings is
 * global-admin only; before this it was shown to everyone. The backend gates the
 * routes behind it independently (get_superuser), so these assertions are about
 * not showing people doors they cannot open — not about security.
 *
 * Mocking note: the shadcn/radix primitives are replaced with plain elements.
 * Radix's DropdownMenu portals its content and only mounts it once opened, which
 * would make every assertion here a dance with pointer events for no gain — the
 * component under test is the item list, not radix.
 */
import { render, screen } from "@testing-library/react";
import React from "react";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { AppSidebar } from "../AppSidebar";

const { useAuthMock, useOrgConfigMock, pushMock } = vi.hoisted(() => ({
  useAuthMock: vi.fn(),
  useOrgConfigMock: vi.fn(),
  pushMock: vi.fn(),
}));

vi.mock("next/navigation", () => ({
  usePathname: () => "/overview",
  useRouter: () => ({ push: pushMock }),
}));

vi.mock("@/lib/auth", () => ({ useAuth: useAuthMock }));
vi.mock("@/context/OrgConfigContext", () => ({ useOrgConfig: useOrgConfigMock }));
vi.mock("@/context/AppConfigContext", () => ({
  useAppConfig: () => ({ config: { uiVersion: null, apiVersion: null } }),
}));
vi.mock("@/context/TelephonyConfigWarningsContext", () => ({
  useTelephonyConfigWarnings: () => ({ warnings: [] }),
}));
vi.mock("@/hooks/useLatestReleaseVersion", () => ({
  useLatestReleaseVersion: () => ({ latestRelease: null, isBehind: false, isLatest: false }),
}));
vi.mock("@/components/BrandLogo", () => ({ BrandLogo: () => <span>logo</span> }));
vi.mock("@/components/layout/SidebarTeamSwitcher", () => ({
  SidebarTeamSwitcher: () => <div>team switcher</div>,
}));
vi.mock("@/components/ThemeSwitcher", () => ({
  default: ({ showLabel }: { showLabel?: boolean }) => (
    <button type="button">{showLabel ? "Dark Mode" : "toggle"}</button>
  ),
}));

// Flatten the primitives so the popover contents are always in the tree.
vi.mock("@/components/ui/dropdown-menu", () => ({
  DropdownMenu: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DropdownMenuContent: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DropdownMenuItem: ({ children, onClick }: { children: React.ReactNode; onClick?: () => void }) => (
    <button type="button" onClick={onClick}>
      {children}
    </button>
  ),
  DropdownMenuLabel: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
  DropdownMenuSeparator: () => <hr />,
  DropdownMenuTrigger: ({ children }: { children: React.ReactNode }) => <div>{children}</div>,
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
    SidebarMenuButton: Pass,
    SidebarMenuItem: Pass,
    SidebarRail: () => null,
    SidebarTrigger: Pass,
    useSidebar: () => ({ state: "expanded", isMobile: false, setOpenMobile: vi.fn() }),
  };
});

vi.mock("@/components/ui/tooltip", () => {
  const Pass = ({ children }: { children?: React.ReactNode }) => <div>{children}</div>;
  return { Tooltip: Pass, TooltipContent: Pass, TooltipTrigger: Pass };
});

const profile = (overrides: Record<string, unknown> = {}) => ({
  id: 7,
  email: "ada@dev.com",
  first_name: "Ada",
  last_name: "Lovelace",
  is_superuser: false,
  auth_provider: "local",
  can_change_password: true,
  ...overrides,
});

function setup({
  isSuperuser = false,
  provider = "local",
  profileOverrides = {},
}: { isSuperuser?: boolean; provider?: string; profileOverrides?: Record<string, unknown> } = {}) {
  useAuthMock.mockReturnValue({ provider, logout: vi.fn(), user: null });
  useOrgConfigMock.mockReturnValue({
    profile: profile(profileOverrides),
    isSuperuser,
    loading: false,
  });
  return render(<AppSidebar />);
}

describe("AppSidebar account menu", () => {
  beforeEach(() => {
    vi.clearAllMocks();
  });

  it("shows the account entries every user gets", () => {
    setup();

    expect(screen.getByText("Account Settings")).toBeDefined();
    expect(screen.getByText("Sign out")).toBeDefined();
  });

  it("shows the address in the popover, without a name line above it", () => {
    setup();

    expect(screen.getByText("ada@dev.com")).toBeDefined();
    // The popover label is the address only; the name lives in the footer pill.
    const label = screen.getByText("ada@dev.com").parentElement;
    expect(label?.textContent).toBe("ada@dev.com");
  });

  it("shows the full name beside the avatar in the footer pill", () => {
    setup();

    expect(screen.getByText("Ada Lovelace")).toBeDefined();
  });

  it("falls back to the provider's display name for the footer pill", () => {
    useAuthMock.mockReturnValue({
      provider: "local",
      logout: vi.fn(),
      user: { displayName: "Grace Hopper", email: "grace@dev.com" },
    });
    useOrgConfigMock.mockReturnValue({ profile: null, isSuperuser: false, loading: true });

    render(<AppSidebar />);

    expect(screen.getByText("Grace Hopper")).toBeDefined();
  });

  it("keeps the theme toggle in the footer, not in the popover", () => {
    setup();

    // Rendered by the mocked ThemeToggle with showLabel falsy.
    expect(screen.getByText("toggle")).toBeDefined();
    expect(screen.queryByText("Dark Mode")).toBeNull();
  });

  it("hides Platform Settings from a non-admin", () => {
    setup({ isSuperuser: false });

    expect(screen.queryByText("Platform Settings")).toBeNull();
  });

  it("shows Platform Settings to a global admin", () => {
    setup({ isSuperuser: true });

    expect(screen.getByText("Platform Settings")).toBeDefined();
  });

  it("renders exactly one Account Settings entry, not one per provider", () => {
    // The footer used to be two near-duplicate blocks branching on `provider`.
    setup({ provider: "stack" });

    expect(screen.getAllByText("Account Settings")).toHaveLength(1);
    expect(screen.getAllByText("Sign out")).toHaveLength(1);
  });

  it("offers the provider's own security page in hosted mode", () => {
    setup({ provider: "stack" });

    expect(screen.getByText("Sign-in & security")).toBeDefined();
  });

  it("does not offer the provider's security page in local mode", () => {
    setup({ provider: "local" });

    expect(screen.queryByText("Sign-in & security")).toBeNull();
  });

  it("uses different sources for the popover address and the pill name", () => {
    useAuthMock.mockReturnValue({
      provider: "local",
      logout: vi.fn(),
      user: { displayName: "Grace Hopper", email: "grace@dev.com" },
    });
    useOrgConfigMock.mockReturnValue({ profile: null, isSuperuser: false, loading: true });

    render(<AppSidebar />);

    // The popover label must resolve to the address, never to displayName —
    // those were once the same fallback chain, which printed one string twice.
    expect(screen.getByText("grace@dev.com")).toBeDefined();
    expect(screen.getByText("Grace Hopper")).toBeDefined();
    expect(screen.getAllByText("Grace Hopper")).toHaveLength(1);
  });

  it("derives the chip initials from the name, not the email local part", () => {
    setup({ profileOverrides: { first_name: "Ada", last_name: "Lovelace" } });

    // "AL", not the "AD" that ada@dev.com would give.
    expect(screen.getByText("AL")).toBeDefined();
  });
});
