"use client";

import { Loader2 } from "lucide-react";

import {
    Card,
    CardContent,
    CardDescription,
    CardHeader,
    CardTitle,
} from "@/components/ui/card";
import { useOrgConfig } from "@/context/OrgConfigContext";

import { ChangePasswordSection } from "./ChangePasswordSection";
import { ProfileSection } from "./ProfileSection";

export default function MyProfilePage() {
    const { profile, loading, refreshConfig } = useOrgConfig();

    return (
        <div className="flex justify-center px-4 py-12">
            <div className="w-full max-w-2xl space-y-6">
                <div>
                    <h1 className="text-2xl font-bold">My Profile</h1>
                    <p className="text-muted-foreground">Manage your personal data</p>
                </div>

                {loading && !profile ? (
                    <div className="flex min-h-[30vh] items-center justify-center">
                        <Loader2 className="h-5 w-5 animate-spin text-muted-foreground" />
                    </div>
                ) : !profile ? (
                    <Card>
                        <CardContent className="py-6 text-sm text-muted-foreground">
                            We couldn&apos;t load your profile. Reload the page to try again.
                        </CardContent>
                    </Card>
                ) : (
                    <>
                        {/*
                          Titled "Username" per the design, even though the card
                          also holds the name fields.
                        */}
                        <Card>
                            <CardHeader>
                                <CardTitle>Username</CardTitle>
                                <CardDescription>
                                    Your sign-in address and the name shown across Dograh.
                                </CardDescription>
                            </CardHeader>
                            <CardContent>
                                <ProfileSection profile={profile} onSaved={refreshConfig} />
                            </CardContent>
                        </Card>

                        {/*
                          can_change_password is computed server-side: false under a
                          hosted auth provider, where the password lives with that
                          provider. Gating on it rather than on the endpoint's
                          response matters because require_local_auth answers 404,
                          not 403 — not something to branch on.
                        */}
                        {profile.can_change_password && (
                            <Card>
                                <CardHeader>
                                    <CardTitle>Change Password</CardTitle>
                                    <CardDescription>
                                        Pick something you don&apos;t use elsewhere.
                                    </CardDescription>
                                </CardHeader>
                                <CardContent>
                                    <ChangePasswordSection />
                                </CardContent>
                            </Card>
                        )}
                    </>
                )}
            </div>
        </div>
    );
}
