"use client";

import { Pencil, Plus } from "lucide-react";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useState } from "react";

import { listUsersApiV1SuperuserUsersGet } from "@/client";
import type { SuperuserUserResponse } from "@/client/types.gen";
import { RequireSuperuser } from "@/components/auth/RequireSuperuser";
import { Button } from "@/components/ui/button";
import { CardContent } from "@/components/ui/card";
import { Pagination } from "@/components/ui/pagination";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import { UserStatusBadge } from "@/components/ui/user-status-badge";

const PAGE_LIMIT = 5;

type UserWithStatus = SuperuserUserResponse & {
  status?: "active" | "inactive";
};

export default function UserManagementPage() {
  const [users, setUsers] = useState<UserWithStatus[]>([]);
  const [currentPage, setCurrentPage] = useState(1);
  const [totalPages, setTotalPages] = useState(1);
  const [totalCount, setTotalCount] = useState(0);
  const [isLoading, setIsLoading] = useState(true);

  const router = useRouter();

  const fetchUsers = useCallback(async (page: number) => {
    setIsLoading(true);
    try {
      const response = await listUsersApiV1SuperuserUsersGet({
        query: { page, limit: PAGE_LIMIT },
      });
      if (response.data) {
        setUsers(response.data.users as UserWithStatus[]);
        setCurrentPage(response.data.page);
        setTotalPages(response.data.total_pages);
        setTotalCount(response.data.total_count);
      }
    } catch (error) {
      console.error("Failed to load users. Please try again.", error);
    } finally {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchUsers(1);
  }, [fetchUsers]);

  const handlePageChange = (page: number) => {
    fetchUsers(page);
  };

  const cellClassName = "text-sm text-semibold";

  return (
    <RequireSuperuser>
      <div className="container mx-auto px-4 py-8 space-y-6">
        <div className="flex items-center justify-between">
          <h1 className="text-2xl font-bold">User Management</h1>
          <Button
            className="!p-2.5 gap-4"
            variant="default"
            size="sm"
            onClick={() => router.push("/account/users/create")}
          >
            <Plus />
            <p>Create User</p>
          </Button>
        </div>
        <CardContent className="p-0">
          <div className="rounded-lg border overflow-hidden">
            <Table>
              <TableHeader>
                <TableRow className="bg-muted/50">
                  <TableHead className="font-semibold w-[35%]">
                    Username
                  </TableHead>
                  <TableHead className="font-semibold w-[20%]">
                    First Name
                  </TableHead>
                  <TableHead className="font-semibold w-[20%]">
                    Last Name
                  </TableHead>
                  <TableHead className="font-semibold w-[15%]">
                    Status
                  </TableHead>
                  <TableHead className="font-semibold w-[10%] text-center">
                    Action
                  </TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {isLoading ? (
                  Array.from({ length: 5 }).map((_, i) => (
                    <TableRow key={i}>
                      {Array.from({ length: 5 }).map((_, j) => (
                        <TableCell key={j}>
                          <Skeleton className="h-4 w-full" />
                        </TableCell>
                      ))}
                    </TableRow>
                  ))
                ) : users.length === 0 ? (
                  <TableRow>
                    <TableCell
                      colSpan={5}
                      className="py-8 text-center text-muted-foreground"
                    >
                      No users found.
                    </TableCell>
                  </TableRow>
                ) : (
                  users.map((user) => (
                    <TableRow key={user.id} className="bg-muted/50">
                      <TableCell className={cellClassName}>
                        {user.email ?? "—"}
                      </TableCell>
                      <TableCell className={cellClassName}>
                        {user.first_name ?? "—"}
                      </TableCell>
                      <TableCell className={cellClassName}>
                        {user.last_name ?? "—"}
                      </TableCell>
                      <TableCell className={cellClassName}>
                        <UserStatusBadge status={user.status} />
                      </TableCell>
                      <TableCell className={`text-center ${cellClassName}`}>
                        <Button
                          className="px-2.5 py-2"
                          variant="outline"
                          size="sm"
                          onClick={() => {
                            const params = new URLSearchParams({
                              email: user.email ?? "",
                              first_name: user.first_name ?? "",
                              last_name: user.last_name ?? "",
                              status: user.status ?? "active",
                            });
                            router.push(`/account/users/${user.id}/edit?${params}`);
                          }}
                        >
                          <Pencil className="h-4 w-4" />
                          Edit
                        </Button>
                      </TableCell>
                    </TableRow>
                  ))
                )}
              </TableBody>
            </Table>
          </div>

          <Pagination
            currentPage={currentPage}
            maxPage={totalPages}
            onPageChange={handlePageChange}
            totalCount={totalCount}
            disabled={isLoading}
          />
        </CardContent>
      </div>
    </RequireSuperuser>
  );
}
