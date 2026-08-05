import { Badge } from "@/components/ui/badge";
import { cn } from "@/lib/utils";

export const UserStatusBadge = ({
  status,
  className,
}: {
  status?: "active" | "inactive";
  className?: string;
}) => {
  return (
    <Badge
      className={cn("capitalize px-2.5 py-1 font-semibold", className)}
      variant={status === "inactive" ? "secondary" : "default"}
    >
      {status ?? "active"}
    </Badge>
  );
};
