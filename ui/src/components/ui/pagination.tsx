import { ChevronLeft, ChevronRight } from "lucide-react";

import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface PaginationProps {
    currentPage: number;
    maxPage: number;
    onPageChange: (page: number) => void;
    disabled?: boolean;
    totalCount?: number;
    className?: string;
}

export function Pagination({
    currentPage,
    maxPage,
    onPageChange,
    disabled = false,
    totalCount,
    className,
}: PaginationProps) {
    if (maxPage <= 1) return null;

    const getPageNumbers = (): number[] => {
        const window = 5;
        const half = Math.floor(window / 2);
        let start = Math.max(1, currentPage - half);
        const end = Math.min(maxPage, start + window - 1);
        start = Math.max(1, end - window + 1);
        return Array.from({ length: end - start + 1 }, (_, i) => start + i);
    };

    return (
        <div className={cn("flex items-center justify-between mt-6", className)}>
            <p className="text-sm text-muted-foreground">
                Page {currentPage} of {maxPage}
                {totalCount !== undefined && ` (${totalCount} total)`}
            </p>

            <div className="flex items-center gap-1">
                <Button
                    variant="outline"
                    size="sm"
                    onClick={() => onPageChange(currentPage - 1)}
                    disabled={disabled || currentPage === 1}
                >
                    <ChevronLeft className="h-4 w-4" />
                    Previous
                </Button>

                {getPageNumbers().map((page) => (
                    <Button
                        key={page}
                        variant={currentPage === page ? "default" : "outline"}
                        size="sm"
                        onClick={() => onPageChange(page)}
                        disabled={disabled}
                    >
                        {page}
                    </Button>
                ))}

                <Button
                    variant="outline"
                    size="sm"
                    onClick={() => onPageChange(currentPage + 1)}
                    disabled={disabled || currentPage === maxPage}
                >
                    Next
                    <ChevronRight className="h-4 w-4" />
                </Button>
            </div>
        </div>
    );
}
