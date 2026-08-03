"use client";

import { Loader2, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import { updateProfileApiV1UserProfilePut } from "@/client/sdk.gen";
import type { ProfileResponse } from "@/client/types.gen";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
    GENERIC_ERROR_MESSAGE,
    PROFILE_MESSAGES,
    type ProfileField,
    validateProfile,
} from "@/lib/accountValidation";
import { detailFromError } from "@/lib/apiError";
import { cn } from "@/lib/utils";

export function ProfileSection({
    profile,
    onSaved,
}: {
    profile: ProfileResponse;
    onSaved: () => void;
}) {
    const [firstName, setFirstName] = useState(profile.first_name ?? "");
    const [lastName, setLastName] = useState(profile.last_name ?? "");
    const [invalidField, setInvalidField] = useState<ProfileField | null>(null);
    const [saving, setSaving] = useState(false);

    // The profile arrives from context, which may still have been loading on the
    // first render. Re-seed the inputs when it lands, but never while the user is
    // mid-edit — hence the dependency on the incoming values only.
    useEffect(() => {
        setFirstName(profile.first_name ?? "");
        setLastName(profile.last_name ?? "");
    }, [profile.first_name, profile.last_name]);

    const handleSave = async () => {
        const failure = validateProfile({ firstName, lastName });
        if (failure) {
            setInvalidField(failure.field);
            toast.error(failure.message);
            return;
        }

        setInvalidField(null);
        setSaving(true);
        try {
            const response = await updateProfileApiV1UserProfilePut({
                body: { first_name: firstName.trim(), last_name: lastName.trim() },
            });
            if (response.error) {
                toast.error(detailFromError(response.error, GENERIC_ERROR_MESSAGE));
                return;
            }
            toast.success(PROFILE_MESSAGES.saved);
            onSaved();
        } catch {
            // Network-level failure: the generated client resolves HTTP errors
            // rather than throwing, so reaching here means the request never
            // completed.
            toast.error(GENERIC_ERROR_MESSAGE);
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="space-y-4">
            <div className="space-y-2">
                <Label htmlFor="username">Username</Label>
                <Input
                    id="username"
                    value={profile.email ?? ""}
                    disabled
                    readOnly
                    aria-readonly
                    className="bg-muted/40 text-muted-foreground focus-visible:border-input focus-visible:ring-0"
                />
                <p className="text-xs text-muted-foreground">
                    Your username is your email address and cannot be changed.
                </p>
            </div>

            <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                    <Label htmlFor="first-name">First name</Label>
                    <Input
                        id="first-name"
                        value={firstName}
                        placeholder={"First name"}
                        onChange={(event) => setFirstName(event.target.value)}
                        aria-invalid={invalidField === "firstName"}
                        className={cn(invalidField === "firstName" && "border-destructive")}
                    />
                </div>
                <div className="space-y-2">
                    <Label htmlFor="last-name">Last name</Label>
                    <Input
                        id="last-name"
                        value={lastName}
                        placeholder={"Last name"}
                        onChange={(event) => setLastName(event.target.value)}
                        aria-invalid={invalidField === "lastName"}
                        className={cn(invalidField === "lastName" && "border-destructive")}
                    />
                </div>
            </div>

            {/* Left-aligned with a save glyph, per the design. */}
            <div className="flex justify-start">
                <Button onClick={handleSave} disabled={saving} className="gap-2">
                    {saving ? (
                        <Loader2 className="h-4 w-4 animate-spin" />
                    ) : (
                        <Save className="h-4 w-4" />
                    )}
                    Save
                </Button>
            </div>
        </div>
    );
}
