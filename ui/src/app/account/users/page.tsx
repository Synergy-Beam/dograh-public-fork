"use client";

import { Terminal, Users } from "lucide-react";

import { RequireSuperuser } from "@/components/auth/RequireSuperuser";
import { Card, CardContent } from "@/components/ui/card";

/**
 * Placeholder for ENTICCP-10337.
 *
 * The nav entry and this route exist now because the account shell's acceptance
 * criteria call for them; the interface itself is a separate ticket. The backend
 * is already in place — GET/POST /api/v1/superuser/users, gated by get_superuser
 * — so 10337 is a UI-only piece of work.
 *
 * Until then this page tells an admin how to actually add someone, which matters
 * because self-service sign-up has been removed: the command line is currently
 * the only route.
 */
export default function UserManagementPage() {
    return (
        <RequireSuperuser>
            <div className="flex justify-center px-4 py-12">
                <div className="w-full max-w-2xl space-y-6">
                    <div>
                        <h1 className="text-2xl font-bold">User Management</h1>
                        <p className="text-muted-foreground">
                            Manage who can access this workspace
                        </p>
                    </div>

                    <Card>
                        <CardContent className="space-y-4 py-6">
                            <div className="flex items-start gap-3">
                                <Users className="mt-0.5 h-5 w-5 shrink-0 text-muted-foreground" />
                                <div className="space-y-1">
                                    <p className="text-sm font-medium">Not available yet</p>
                                    <p className="text-sm text-muted-foreground">
                                        Listing and inviting people from here is still being
                                        built.
                                    </p>
                                </div>
                            </div>

                            <div className="flex items-start gap-3 border-t border-border/60 pt-4">
                                <Terminal className="mt-0.5 h-5 w-5 shrink-0 text-muted-foreground" />
                                <div className="space-y-2">
                                    <p className="text-sm font-medium">
                                        Adding someone in the meantime
                                    </p>
                                    <p className="text-sm text-muted-foreground">
                                        Run this on the server. Anyone whose email shares your
                                        domain joins this workspace.
                                    </p>
                                    <pre className="overflow-x-auto rounded-md bg-muted/50 p-3 text-xs">
                                        <code>
                                            bash scripts/run_create_superadmin.sh --email
                                            person@yourdomain.com
                                        </code>
                                    </pre>
                                    <p className="text-xs text-muted-foreground">
                                        That command creates a global admin. See the Global admin
                                        page in the deployment docs.
                                    </p>
                                </div>
                            </div>
                        </CardContent>
                    </Card>
                </div>
            </div>
        </RequireSuperuser>
    );
}
