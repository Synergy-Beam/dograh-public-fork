import type { ReactNode } from "react";

import { RequireSuperuser } from "@/components/auth/RequireSuperuser";

/**
 * Gates every /superadmin route behind the global admin role.
 *
 * These pages previously rendered for anyone who navigated to them — only the
 * API calls behind them failed, with a 403. A nested layout covers the whole
 * subtree without touching the pages themselves.
 */
export default function SuperadminLayout({ children }: { children: ReactNode }) {
    return <RequireSuperuser>{children}</RequireSuperuser>;
}
