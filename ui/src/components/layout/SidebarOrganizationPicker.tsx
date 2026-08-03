"use client";

import { Check, ChevronDown } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { useUserOrganizations } from "@/hooks/useUserOrganizations";

import { OrganizationLogo } from "../ui/organization-logo";

const SidebarOrganizationMenuHeader = ({ text }: { text: string }) => {
  return (
    <p className="font-medium text-sidebar-accent-foreground px-2 py-1">
      {text}
    </p>
  );
};

const SidebarOrganizationOption = ({
  organization,
  icon,
  ...props
}: {
  organization: string;
  icon: React.ReactNode | null;
} & React.ComponentProps<"button">) => {
  return (
    <Button
      className="w-full justify-between bg-background border-2 border-primary-foreground !py-1.5 hover:bg-accent"
      {...props}
    >
      <div className="flex items-center gap-2">
        <OrganizationLogo name={organization} />

        <p className="font-normal text-sidebar-accent-foreground max-w-[135px] truncate text-ellipsis">
          {organization}
        </p>
      </div>
      {icon}
    </Button>
  );
};

export const SidebarOrganizationPicker = ({
  collapse,
}: {
  collapse: boolean;
}) => {
  const [isSwitching, setIsSwitching] = useState(true);
  const [isOpen, setIsOpen] = useState(false);

  const organizations = useUserOrganizations();

  if (!organizations) {
    return null;
  }
  const { currentOrganization, availableOrganizations } = organizations;

  return (
    <div className="px-1">
      <DropdownMenu open={isOpen} onOpenChange={setIsOpen}>
        <DropdownMenuTrigger asChild>
          {!collapse ? (
            <SidebarOrganizationOption
              organization={currentOrganization}
              icon={
                <ChevronDown
                  className={`!size-3 text-sidebar-accent-foreground ${isOpen ? "rotate-180" : ""} transition-transform duration-200 ease-in-out`}
                />
              }
              disabled={isSwitching}
            />
          ) : (
            <Button
              disabled={isSwitching}
              className="w-full items-center justify-center bg-background border-2 border-primary-foreground !py-1.5 hover:bg-accent !px-1"
            >
              <OrganizationLogo name={currentOrganization} />
            </Button>
          )}
        </DropdownMenuTrigger>
        <DropdownMenuContent
          className="bg-background p-1 w-[224px]"
          align={collapse ? "start" : "center"}
          side={collapse ? "right" : "bottom"}
        >
          <SidebarOrganizationMenuHeader text="Current team" />
          <SidebarOrganizationOption
            organization={currentOrganization}
            icon={<Check className="!size-3 text-sidebar-accent-foreground" />}
            className="w-full justify-between bg-background !py-1.5 hover:bg-accent !px-1.5"
          />
          {availableOrganizations.length > 0 && (
            <SidebarOrganizationMenuHeader text="Other teams" />
          )}
          {availableOrganizations.map((organization) => (
            <SidebarOrganizationOption
              key={organization}
              onClick={() => {
                setIsOpen(false);
                setIsSwitching(true);

                setTimeout(() => {
                  setIsSwitching(false);
                }, 3000);
              }}
              disabled={isSwitching}
              organization={organization}
              icon={null}
              className="w-full justify-between bg-background !py-1.5 hover:bg-accent px-1.5"
            />
          ))}
        </DropdownMenuContent>
      </DropdownMenu>
    </div>
  );
};
