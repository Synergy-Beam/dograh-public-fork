import { toast } from "sonner";

import { ErrorToast } from "./ErrorToast";

export const toastError = ({
  message,
  id,
  duration,
}: {
  message: string;
  id?: string;
  duration?: number;
}) => {
  toast.custom(() => <ErrorToast message={message} />, {
    id,
    duration: duration ?? 5000,
    position: "top-right",
  });
};
