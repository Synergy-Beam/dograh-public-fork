import { TriangleAlert } from "lucide-react";

export const ErrorToast = ({ message }: { message: string }) => {
  return (
    <div className="p-3 rounded-md flex items-start gap-2.5 max-w-[380px] bg-[#460809]">
      <TriangleAlert
        fill="#FF4D4D"
        className="!w-[21px] !h-[21px]"
        color="#460809"
      />
      <div className="flex flex-col items-start w-full gap-1.5">
        <p className="text-sm font-medium text-white">Error</p>
        <p className="text-sm text-[#FFA3A3]">{message}</p>
      </div>
    </div>
  );
};
