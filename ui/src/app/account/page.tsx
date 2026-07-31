import { redirect } from "next/navigation";

/**
 * My Profile is the default selected item, so /account is just a pointer at it.
 * Server-side redirect, so there is no flash of an empty shell.
 */
export default function AccountIndexPage() {
    redirect("/account/profile");
}
