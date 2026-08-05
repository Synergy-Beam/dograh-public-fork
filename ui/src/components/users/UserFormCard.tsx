"use client";

import { Check, Loader2, X } from "lucide-react";

import type { PasswordPolicyRule } from "@/client/types.gen";
import { Button } from "@/components/ui/button";
import {
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
} from "@/components/ui/select";
import { UserStatusBadge } from "@/components/ui/user-status-badge";
import { evaluatePasswordRules } from "@/lib/accountValidation";
import { cn } from "@/lib/utils";

export type UserStatus = "active" | "inactive";

export type InvalidField =
  | "firstName"
  | "lastName"
  | "username"
  | "newPassword"
  | "confirmPassword";

export interface UserFormValues {
  firstName: string;
  lastName: string;
  username: string;
  status: UserStatus;
  newPassword: string;
  confirmPassword: string;
}

interface UserFormCardProps {
  mode: "create" | "edit";
  values: UserFormValues;
  onChange: (values: Partial<UserFormValues>) => void;
  invalidField: InvalidField | null;
  rules: PasswordPolicyRule[];
  onSubmit: () => void;
  saving?: boolean;
  /** Read-only email shown in edit mode (replaces username + domain input) */
  email?: string;
  currentOrganization?: string;
}

export function UserFormCard({
  mode,
  values,
  onChange,
  invalidField,
  rules,
  onSubmit,
  saving = false,
  email,
  currentOrganization = "",
}: UserFormCardProps) {
  const evaluated = evaluatePasswordRules(values.newPassword, rules);

  return (
    <div className="mt-5 bg-muted/50 rounded-lg border-[1px] border-border">
      <CardHeader>
        <CardTitle className="font-bold text-xl">User Details</CardTitle>
        <CardDescription className="text-sm text-muted-foreground">
          {mode === "create"
            ? "Fill in the details to create a new user account."
            : "Update the user's details below."}
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Row 1: Username / Email | Status */}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="username" className="text-sm font-medium">
              Username
            </Label>
            {mode === "create" ? (
              <div className="flex">
                <Input
                  id="username"
                  placeholder="Username"
                  value={values.username}
                  onChange={(e) => onChange({ username: e.target.value })}
                  aria-invalid={invalidField === "username"}
                  className={cn(
                    "rounded-r-none",
                    invalidField === "username" && "border-destructive",
                    "!bg-background",
                  )}
                />
                <div className="flex h-9 items-center rounded-r-md border border-l-0 bg-muted px-3 text-sm text-muted-foreground whitespace-nowrap">
                  @{currentOrganization}
                </div>
              </div>
            ) : (
              <div className="flex">
                <Input
                  id="username"
                  value={email?.split("@")[0] ?? ""}
                  readOnly
                  disabled
                  className="rounded-r-none text-muted-foreground !bg-background"
                />
                <div className="flex h-9 items-center rounded-r-md border border-l-0 bg-muted px-3 text-sm text-muted-foreground whitespace-nowrap">
                  @{email?.split("@")[1] ?? ""}
                </div>
              </div>
            )}
          </div>

          <div className="space-y-2">
            <Label className="text-sm font-medium">Status</Label>
            <Select
              value={values.status}
              onValueChange={(v) => onChange({ status: v as UserStatus })}
            >
              <SelectTrigger className="w-full !bg-background cursor-pointer">
                <UserStatusBadge status={values.status} className="py-0" />
              </SelectTrigger>
              <SelectContent className="!bg-background gap-1.5">
                <SelectItem
                  value="active"
                  className="!bg-background cursor-pointer !hover:bg-muted/50"
                >
                  <UserStatusBadge status={"active"} className="py-0" />
                </SelectItem>
                <SelectItem
                  value="inactive"
                  className="!bg-background cursor-pointer !hover:bg-muted/50"
                >
                  <UserStatusBadge status={"inactive"} className="py-0" />
                </SelectItem>
              </SelectContent>
            </Select>
          </div>
        </div>

        {/* Row 2: First Name | Last Name */}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="firstName" className="text-sm font-medium">
              First Name <span className="text-destructive">*</span>
            </Label>
            <Input
              id="firstName"
              placeholder="First Name"
              value={values.firstName}
              onChange={(e) => onChange({ firstName: e.target.value })}
              aria-invalid={invalidField === "firstName"}
              className={cn(
                "!bg-background",
                invalidField === "firstName" && "border-destructive",
              )}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="lastName" className="text-sm font-medium">
              Last Name <span className="text-destructive">*</span>
            </Label>
            <Input
              id="lastName"
              placeholder="Last Name"
              value={values.lastName}
              onChange={(e) => onChange({ lastName: e.target.value })}
              aria-invalid={invalidField === "lastName"}
              className={cn(
                "!bg-background",
                invalidField === "lastName" && "border-destructive",
              )}
            />
          </div>
        </div>

        {/* Row 3: New Password | Confirm Password */}
        <div className="grid gap-4 sm:grid-cols-2">
          <div className="space-y-2">
            <Label htmlFor="newPassword" className="text-sm font-medium">
              New Password
              {mode === "create" && (
                <span className="text-destructive"> *</span>
              )}
              {mode === "edit" && (
                <span className="ml-1 text-xs text-muted-foreground font-normal">
                  (leave blank to keep current)
                </span>
              )}
            </Label>
            <Input
              id="newPassword"
              type="password"
              autoComplete="new-password"
              placeholder="Enter password"
              value={values.newPassword}
              onChange={(e) => onChange({ newPassword: e.target.value })}
              aria-invalid={invalidField === "newPassword"}
              className={cn(
                "!bg-background",
                invalidField === "newPassword" && "border-destructive",
              )}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="confirmPassword" className="text-sm font-medium">
              Confirm Password
            </Label>
            <Input
              id="confirmPassword"
              type="password"
              autoComplete="new-password"
              placeholder="Enter password"
              value={values.confirmPassword}
              onChange={(e) => onChange({ confirmPassword: e.target.value })}
              aria-invalid={invalidField === "confirmPassword"}
              className={cn(
                "!bg-background",
                invalidField === "confirmPassword" && "border-destructive",
              )}
            />
          </div>
        </div>

        {/* Password rules */}
        {evaluated.length > 0 && (
          <div className="rounded-lg border border-border/60 bg-background p-3">
            <p className="mb-2 text-sm font-medium">Password must contain:</p>
            <ul className="grid gap-x-6 gap-y-1 sm:grid-cols-2">
              {evaluated.map((rule) => (
                <li
                  key={rule.id}
                  className={cn(
                    "flex items-center gap-2 text-xs",
                    rule.satisfied
                      ? "text-emerald-600 dark:text-emerald-400"
                      : "text-muted-foreground",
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
        {/* Submit */}
        <Button onClick={onSubmit} disabled={saving} className="w-full mt-2">
          {saving && <Loader2 className="h-4 w-4 animate-spin" />}
          {mode === "create" ? "Create User" : "Save Changes"}
        </Button>
      </CardContent>
    </div>
  );
}
