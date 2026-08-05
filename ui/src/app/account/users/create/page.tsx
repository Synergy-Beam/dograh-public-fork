"use client";

import { ArrowLeft } from "lucide-react";
import { useRouter } from "next/navigation";
import { useEffect, useState } from "react";

import {
  createUserApiV1SuperuserUsersPost,
  getPasswordPolicyApiV1AuthPasswordPolicyGet,
} from "@/client/sdk.gen";
import type { PasswordPolicyRule } from "@/client/types.gen";
import { RequireSuperuser } from "@/components/auth/RequireSuperuser";
import { toastError } from "@/components/toasts/error/error-toast";
import type {
  InvalidField,
  UserFormValues,
} from "@/components/users/UserFormCard";
import { UserFormCard } from "@/components/users/UserFormCard";
import { useUserOrganizations } from "@/hooks/useUserOrganizations";
import {
  failedRuleIds,
  GENERIC_ERROR_MESSAGE,
  validatePasswordChange,
} from "@/lib/accountValidation";

const DEFAULT_VALUES: UserFormValues = {
  firstName: "",
  lastName: "",
  username: "",
  status: "active",
  newPassword: "",
  confirmPassword: "",
};

export default function CreateUserPage() {
  const router = useRouter();
  const orgs = useUserOrganizations();
  const currentOrganization = orgs?.currentOrganization ?? "";

  const [values, setValues] = useState<UserFormValues>(DEFAULT_VALUES);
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
    if (!values.username.trim()) {
      setInvalidField("username");
      toastError({ message: "Please enter a username." });
      return;
    }

    const passwordFailure = validatePasswordChange({
      newPassword: values.newPassword,
      confirmPassword: values.confirmPassword,
      failedRuleIds: failedRuleIds(values.newPassword, rules),
    });
    if (passwordFailure) {
      setInvalidField(passwordFailure.field as InvalidField);
      toastError({ message: passwordFailure.message });
      return;
    }

    setInvalidField(null);
    setSaving(true);
    try {
      const response = await createUserApiV1SuperuserUsersPost({
        body: {
          email: `${values.username.trim()}@${currentOrganization}`,
          first_name: values.firstName.trim(),
          last_name: values.lastName.trim(),
          password: values.newPassword,
          status: values.status,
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
            <h1 className="text-2xl font-semibold leading-0">Create User</h1>
          </div>
          <p className="text-sm text-muted-foreground">
            Create a new user account
          </p>
        </div>

        <UserFormCard
          mode="create"
          values={values}
          onChange={handleChange}
          invalidField={invalidField}
          rules={rules}
          onSubmit={handleSubmit}
          saving={saving}
          currentOrganization={currentOrganization}
        />
      </div>
    </RequireSuperuser>
  );
}
