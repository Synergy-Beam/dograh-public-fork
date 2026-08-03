"use client";

import { Check, Loader2, Save, X } from "lucide-react";
import { useEffect, useState } from "react";
import { toast } from "sonner";

import {
    changePasswordApiV1UserPasswordPost,
    getPasswordPolicyApiV1AuthPasswordPolicyGet,
} from "@/client/sdk.gen";
import type { PasswordPolicyRule } from "@/client/types.gen";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
    evaluatePasswordRules,
    failedRuleIds,
    GENERIC_ERROR_MESSAGE,
    PASSWORD_MESSAGES,
    type PasswordField,
    validatePasswordChange,
} from "@/lib/accountValidation";
import { cn } from "@/lib/utils";

export function ChangePasswordSection() {
    const [rules, setRules] = useState<PasswordPolicyRule[]>([]);
    const [newPassword, setNewPassword] = useState("");
    const [confirmPassword, setConfirmPassword] = useState("");
    const [invalidField, setInvalidField] = useState<PasswordField | null>(null);
    const [saving, setSaving] = useState(false);

    // The rule list is served by the backend so this checklist is generated, not
    // a second copy of the policy that can drift from it.
    useEffect(() => {
        let active = true;
        getPasswordPolicyApiV1AuthPasswordPolicyGet()
            .then((response) => {
                if (active && response.data) {
                    setRules(response.data.rules);
                }
            })
            .catch(() => {
                // A missing checklist is cosmetic; the server still enforces the
                // policy and reports failures on save.
            });
        return () => {
            active = false;
        };
    }, []);

    const evaluated = evaluatePasswordRules(newPassword, rules);

    const handleSave = async () => {
        const failure = validatePasswordChange({
            newPassword,
            confirmPassword,
            failedRuleIds: failedRuleIds(newPassword, rules),
        });
        if (failure) {
            setInvalidField(failure.field);
            toast.error(failure.message);
            return;
        }

        setInvalidField(null);
        setSaving(true);
        try {
            const response = await changePasswordApiV1UserPasswordPost({
                body: { new_password: newPassword },
            });
            if (response.error) {
                // The backend is the only party that can compare against the
                // current password, so this specific 400 gets the AC's wording
                // rather than the generic failure message.
                const detail =
                    typeof (response.error as { detail?: unknown }).detail === "string"
                        ? ((response.error as { detail: string }).detail)
                        : "";
                if (detail.includes("must be different")) {
                    setInvalidField("newPassword");
                    toast.error(PASSWORD_MESSAGES.sameAsCurrent);
                    return;
                }
                toast.error(GENERIC_ERROR_MESSAGE);
                return;
            }

            toast.success(PASSWORD_MESSAGES.saved);
            setNewPassword("");
            setConfirmPassword("");
        } catch {
            toast.error(GENERIC_ERROR_MESSAGE);
        } finally {
            setSaving(false);
        }
    };

    return (
        <div className="space-y-4">
            {/*
              The checklist sits in its own bordered panel, two columns, per the
              design. Rules come from the backend, so the count is not fixed here.
            */}
            {evaluated.length > 0 && (
                <div className="rounded-lg border border-border/60 bg-muted/20 p-3">
                    <p className="mb-2 text-sm font-medium">Password must contain:</p>
                    <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
                        {evaluated.map((rule) => (
                            <li
                                key={rule.id}
                                className={cn(
                                    "flex items-center gap-2 text-xs",
                                    rule.satisfied
                                        ? "text-emerald-600 dark:text-emerald-400"
                                        : "text-muted-foreground"
                                )}
                            >
                                {rule.satisfied ? (
                                    <Check className="h-3.5 w-3.5 shrink-0" />
                                ) : (
                                    <X className="h-3.5 w-3.5 shrink-0" />
                                )}
                                {rule.label}
                            </li>
                        ))}
                    </ul>
                </div>
            )}

            <div className="grid gap-4 sm:grid-cols-2">
                <div className="space-y-2">
                    <Label htmlFor="new-password">New Password</Label>
                    <Input
                        id="new-password"
                        type="password"
                        autoComplete="new-password"
                        value={newPassword}
                        placeholder={"Enter password"}
                        onChange={(event) => setNewPassword(event.target.value)}
                        aria-invalid={invalidField === "newPassword"}
                        className={cn(invalidField === "newPassword" && "border-destructive")}
                    />
                </div>
                <div className="space-y-2">
                    <Label htmlFor="confirm-password">Confirm Password</Label>
                    <Input
                        id="confirm-password"
                        type="password"
                        autoComplete="new-password"
                        value={confirmPassword}
                        placeholder={"Enter password"}
                        onChange={(event) => setConfirmPassword(event.target.value)}
                        aria-invalid={invalidField === "confirmPassword"}
                        className={cn(invalidField === "confirmPassword" && "border-destructive")}
                    />
                </div>
            </div>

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
