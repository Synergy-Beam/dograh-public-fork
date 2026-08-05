"use client";

import { ArrowLeft } from "lucide-react";
import { useParams, useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";

import {
  getPasswordPolicyApiV1AuthPasswordPolicyGet,
  updateUserApiV1SuperuserUsersUserIdPatch,
} from "@/client/sdk.gen";
import type { PasswordPolicyRule } from "@/client/types.gen";
import { RequireSuperuser } from "@/components/auth/RequireSuperuser";
import { toastError } from "@/components/toasts/error/error-toast";
import type {
  InvalidField,
  UserFormValues,
  UserStatus,
} from "@/components/users/UserFormCard";
import { UserFormCard } from "@/components/users/UserFormCard";
import {
  failedRuleIds,
  GENERIC_ERROR_MESSAGE,
  PASSWORD_MESSAGES,
} from "@/lib/accountValidation";

export default function EditUserPage() {
  const router = useRouter();
  const params = useParams<{ id: string }>();
  const searchParams = useSearchParams();
  const userId = parseInt(params.id, 10);

  // User data passed via URL params from the list page
  const email = searchParams.get("email") ?? "";
  const initialStatus = (searchParams.get("status") ?? "active") as UserStatus;

  const [values, setValues] = useState<UserFormValues>({
    firstName: searchParams.get("first_name") ?? "",
    lastName: searchParams.get("last_name") ?? "",
    username: "",
    status: initialStatus,
    newPassword: "",
    confirmPassword: "",
  });
  const [invalidField, setInvalidField] = useState<InvalidField | null>(null);
  const [saving, setSaving] = useState(false);
  const [rules, setRules] = useState<PasswordPolicyRule[]>([]);

  useEffect(() => {
    let active = true;
    getPasswordPolicyApiV1AuthPasswordPolicyGet()
      .then((r) => {
        if (active && r.data) setRules(r.data.rules);
      })
      .catch(() => {});
    return () => {
      active = false;
    };
  }, []);

  const handleChange = (partial: Partial<UserFormValues>) =>
    setValues((v) => ({ ...v, ...partial }));

  const handleSubmit = async () => {
    if (!values.firstName.trim()) {
      setInvalidField("firstName");
      toastError({ message: "Please enter a first name." });
      return;
    }
    if (!values.lastName.trim()) {
      setInvalidField("lastName");
      toastError({ message: "Please enter a last name." });
      return;
    }

    // Password is optional — only validate if the user typed something
    if (values.newPassword) {
      if (values.newPassword !== values.confirmPassword) {
        setInvalidField("confirmPassword");
        toastError({ message: PASSWORD_MESSAGES.mismatch });
        return;
      }
      const failed = failedRuleIds(values.newPassword, rules);
      if (failed.length > 0) {
        setInvalidField("newPassword");
        toastError({ message: PASSWORD_MESSAGES.policy });
        return;
      }
    }

    setInvalidField(null);
    setSaving(true);
    try {
      const response = await updateUserApiV1SuperuserUsersUserIdPatch({
        path: { user_id: userId },
        body: {
          first_name: values.firstName.trim(),
          last_name: values.lastName.trim(),
          status: values.status,
          ...(values.newPassword ? { password: values.newPassword } : {}),
        },
      });
      if (response.error) {
        toastError({
          message:
            (response.error as { detail?: string }).detail ??
            GENERIC_ERROR_MESSAGE,
        });
        return;
      }
      router.push("/account/users");
    } catch {
      toastError({ message: GENERIC_ERROR_MESSAGE });
    } finally {
      setSaving(false);
    }
  };

  return (
    <RequireSuperuser>
      <div className="container mx-auto px-4 py-8 max-w-2xl space-y-2">
        <div className="flex flex-col items-start gap-2 pl-1">
          <div className="flex items-center gap-3">
            <button
              className=" cursor-pointer"
              onClick={() => router.push("/account/users")}
            >
              <ArrowLeft width={23} height={23} />
            </button>
            <h1 className="text-2xl font-semibold leading-0">Edit User</h1>
          </div>
          <p className="text-sm text-muted-foreground">
            Update user account details
          </p>
        </div>

        <UserFormCard
          mode="edit"
          values={values}
          onChange={handleChange}
          invalidField={invalidField}
          rules={rules}
          onSubmit={handleSubmit}
          saving={saving}
          email={email}
        />
      </div>
    </RequireSuperuser>
  );
}
