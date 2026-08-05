"use client";

import { useOrgConfig } from "@/context/OrgConfigContext";

export const useUserOrganizations = (): {
  currentOrganization: string;
  availableOrganizations: string[];
} | null => {
  const context = useOrgConfig();

  if (!context.orgContext?.organization_name) {
    return null;
  }

  return {
    currentOrganization: context.orgContext?.organization_name,
    availableOrganizations: [],
  };
};
