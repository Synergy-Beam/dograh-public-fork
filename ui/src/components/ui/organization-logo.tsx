export const OrganizationLogo = ({ name }: { name?: string }) => {
  const firstLetter = name?.trim()?.[0]?.toUpperCase() ?? "U";

  return (
    <div className="w-6 h-6 rounded-sm flex items-center justify-center bg-primary text-primary-foreground text-[13px]">
      {firstLetter}
    </div>
  );
};
