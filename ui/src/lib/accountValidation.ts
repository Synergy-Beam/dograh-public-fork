/**
 * Client-side validation for the Account Settings forms.
 *
 * Kept as pure functions rather than inline checks so the precedence is written
 * down and testable. Only one toast is shown per save, and which one is not
 * obvious when several fields are wrong at once — that ordering is the whole
 * point of this module.
 *
 * The strings are fixed by the acceptance criteria. Do not reword them without
 * updating the AC: they are what the tests assert on.
 */

export const PROFILE_MESSAGES = {
    firstNameRequired: "Please enter a first name.",
    lastNameRequired: "Please enter a last name.",
    saved: "Profile updated successfully",
} as const;

export const PASSWORD_MESSAGES = {
    mismatch: "Password does not match!",
    policy: "To continue, please fill in all fields correctly!",
    sameAsCurrent: "New password must be different.",
    saved: "Password updated successfully",
} as const;

export const GENERIC_ERROR_MESSAGE = "Something went wrong. We're here to help";

export type ProfileField = "firstName" | "lastName";
export type PasswordField = "newPassword" | "confirmPassword";

export type ValidationFailure<TField extends string> = {
    /** Which input to outline in red. */
    field: TField;
    /** Toast text, verbatim from the AC. */
    message: string;
};

/**
 * Validates the name form.
 *
 * Precedence: first name before last name. The AC does not specify an order, so
 * top-to-bottom is used — it matches where the user's eye already is.
 */
export function validateProfile(values: {
    firstName: string;
    lastName: string;
}): ValidationFailure<ProfileField> | null {
    if (!values.firstName.trim()) {
        return { field: "firstName", message: PROFILE_MESSAGES.firstNameRequired };
    }
    if (!values.lastName.trim()) {
        return { field: "lastName", message: PROFILE_MESSAGES.lastNameRequired };
    }
    return null;
}

/**
 * Validates the change-password form.
 *
 * Precedence: confirmation mismatch first, then the policy. A mismatch is the
 * more likely mistake and points at a specific field, whereas the policy message
 * is generic; reporting the policy first would send someone rewriting a password
 * that was fine.
 *
 * "New password must be different" is absent here on purpose — only the server
 * can tell, since the client never sees the current password's hash. The caller
 * maps that 400 to PASSWORD_MESSAGES.sameAsCurrent.
 *
 * `failedRuleIds` is what evaluatePasswordRules returned for the new password;
 * an empty array means every rule passed.
 */
export function validatePasswordChange(values: {
    newPassword: string;
    confirmPassword: string;
    failedRuleIds: string[];
}): ValidationFailure<PasswordField> | null {
    if (values.newPassword !== values.confirmPassword) {
        return { field: "confirmPassword", message: PASSWORD_MESSAGES.mismatch };
    }
    if (values.failedRuleIds.length > 0) {
        return { field: "newPassword", message: PASSWORD_MESSAGES.policy };
    }
    return null;
}

/**
 * Which policy rules a candidate password fails.
 *
 * The rule list comes from the backend (GET /api/v1/auth/password-policy) so the
 * checklist is never a second, drifting copy of the policy. Only the predicates
 * live here, keyed by the ids the backend publishes.
 *
 * An unknown id is treated as satisfied rather than failed: a backend that adds a
 * rule this build does not recognise should not make every password unsavable.
 * The server rejects it regardless, with its own message.
 */
const RULE_PREDICATES: Record<string, (password: string) => boolean> = {
    min_length: (password) => password.length >= 8,
    lowercase: (password) => /[a-z]/.test(password),
    uppercase: (password) => /[A-Z]/.test(password),
    digit: (password) => /\d/.test(password),
    symbol: (password) => /[^A-Za-z0-9]/.test(password),
};

export function evaluatePasswordRules(
    password: string,
    rules: { id: string; label: string }[]
): { id: string; label: string; satisfied: boolean }[] {
    return rules.map((rule) => ({
        ...rule,
        satisfied: RULE_PREDICATES[rule.id]?.(password) ?? true,
    }));
}

export function failedRuleIds(
    password: string,
    rules: { id: string; label: string }[]
): string[] {
    return evaluatePasswordRules(password, rules)
        .filter((rule) => !rule.satisfied)
        .map((rule) => rule.id);
}
