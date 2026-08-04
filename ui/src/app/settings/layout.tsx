import type { ReactNode } from "react";

import { RequireSuperuser } from "@/components/auth/RequireSuperuser";

/**
 * Platform Settings is global-admin only.
 *
 * Hiding the account-menu entry is not enough on its own — the page rendered for
 * anyone who navigated here directly.
 *
 * This is presentation, not enforcement. Unlike /superadmin, whose endpoints are
 * gated by the backend's get_superuser dependency, the endpoints behind this page
 * (GET/PUT /api/v1/organizations/preferences and the Langfuse credential routes)
 * only require an authenticated organization member. Until those are tightened,
 * a determined non-admin can still reach them with a direct API call.
 */
export default function SettingsLayout({ children }: { children: ReactNode }) {
    return <RequireSuperuser>{children}</RequireSuperuser>;
}
