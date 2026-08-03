"use client";

import { useOrgConfig } from "@/context/OrgConfigContext";
import { LocalUser } from "@/lib/auth";

//TODO: add type for IOrganization when it's implemented in the future
export const useUserOrganizations = (): {
  currentOrganization: { id: number; name: string } | null;
  availableOrganizations: { id: number; name: string }[];
} => {
  const context = useOrgConfig();

  const user = context.user as LocalUser | null;

  if (!context.orgContext?.organization_id || !user?.email) {
    return {
      currentOrganization: null,
      availableOrganizations: [],
    };
  }

  return {
    currentOrganization: {
      id: context.orgContext?.organization_id,
      name: user.email,
    },
    availableOrganizations: [],
  };
};
