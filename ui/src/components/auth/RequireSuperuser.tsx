"use client";

import { Loader2 } from "lucide-react";
import { useRouter } from "next/navigation";
import { type ReactNode, useEffect } from "react";

import { useOrgConfig } from "@/context/OrgConfigContext";

/**
 * Hides a page from anyone who is not a global admin.
 *
 * Cosmetic only, and deliberately so: every endpoint behind these pages is
 * already gated by the backend's `get_superuser` dependency, which returns 403.
 * This exists because rendering an admin console to a non-admin — even a
 * non-functional one — invites confusion and bug reports.
 */
export function RequireSuperuser({ children }: { children: ReactNode }) {
    const { isSuperuser, loading } = useOrgConfig();
    const router = useRouter();

    useEffect(() => {
        if (!loading && !isSuperuser) {
            router.replace("/overview");
        }
    }, [loading, isSuperuser, router]);

    if (loading) {
        return (
            <div className="flex min-h-[40vh] items-center justify-center">
                <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
            </div>
        );
    }

    if (!isSuperuser) {
        // The redirect above is in flight; render nothing rather than a flash of
        // admin chrome.
        return null;
    }

    return <>{children}</>;
}
