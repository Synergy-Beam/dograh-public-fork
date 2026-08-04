import { describe, expect, it } from "vitest";

import {
    evaluatePasswordRules,
    failedRuleIds,
    PASSWORD_MESSAGES,
    PROFILE_MESSAGES,
    validatePasswordChange,
    validateProfile,
} from "./accountValidation";

const MIN_LENGTH_RULE = { id: "min_length", label: "At least 8 characters" };

describe("validateProfile", () => {
    it("accepts both names present", () => {
        expect(validateProfile({ firstName: "Ada", lastName: "Lovelace" })).toBeNull();
    });

    it.each(["", "   ", "\t\n"])("rejects a blank first name (%j)", (firstName) => {
        expect(validateProfile({ firstName, lastName: "Lovelace" })).toEqual({
            field: "firstName",
            message: PROFILE_MESSAGES.firstNameRequired,
        });
    });

    it.each(["", "   "])("rejects a blank last name (%j)", (lastName) => {
        expect(validateProfile({ firstName: "Ada", lastName })).toEqual({
            field: "lastName",
            message: PROFILE_MESSAGES.lastNameRequired,
        });
    });

    it("reports the first name first when both are blank", () => {
        // Only one toast is shown per save, so the order is a real decision.
        expect(validateProfile({ firstName: "", lastName: "" })?.field).toBe("firstName");
    });
});

describe("validatePasswordChange", () => {
    it("accepts a matching password that satisfies the policy", () => {
        expect(
            validatePasswordChange({
                newPassword: "a-good-password",
                confirmPassword: "a-good-password",
                failedRuleIds: [],
            })
        ).toBeNull();
    });

    it("reports a mismatch against the confirm field", () => {
        expect(
            validatePasswordChange({
                newPassword: "a-good-password",
                confirmPassword: "typo",
                failedRuleIds: [],
            })
        ).toEqual({ field: "confirmPassword", message: PASSWORD_MESSAGES.mismatch });
    });

    it("reports a policy failure against the new-password field", () => {
        expect(
            validatePasswordChange({
                newPassword: "short",
                confirmPassword: "short",
                failedRuleIds: ["min_length"],
            })
        ).toEqual({ field: "newPassword", message: PASSWORD_MESSAGES.policy });
    });

    it("prefers the mismatch over the policy failure", () => {
        // Reporting the policy first would send someone rewriting a password that
        // was fine, when the real mistake was the confirmation.
        expect(
            validatePasswordChange({
                newPassword: "short",
                confirmPassword: "different",
                failedRuleIds: ["min_length"],
            })
        ).toEqual({ field: "confirmPassword", message: PASSWORD_MESSAGES.mismatch });
    });

    it("treats two empty fields as matching, leaving the policy to reject them", () => {
        expect(
            validatePasswordChange({
                newPassword: "",
                confirmPassword: "",
                failedRuleIds: ["min_length"],
            })
        ).toEqual({ field: "newPassword", message: PASSWORD_MESSAGES.policy });
    });

    it("never returns the same-as-current message", () => {
        // Only the server can detect that; the client has no access to the hash.
        const outcomes = [
            validatePasswordChange({ newPassword: "x", confirmPassword: "y", failedRuleIds: [] }),
            validatePasswordChange({ newPassword: "x", confirmPassword: "x", failedRuleIds: ["min_length"] }),
        ];
        for (const outcome of outcomes) {
            expect(outcome?.message).not.toBe(PASSWORD_MESSAGES.sameAsCurrent);
        }
    });
});

describe("evaluatePasswordRules", () => {
    it("marks min_length satisfied only from 8 characters", () => {
        expect(evaluatePasswordRules("a".repeat(7), [MIN_LENGTH_RULE])[0].satisfied).toBe(false);
        expect(evaluatePasswordRules("a".repeat(8), [MIN_LENGTH_RULE])[0].satisfied).toBe(true);
    });

    it("evaluates each of the known rule ids", () => {
        const rules = [
            { id: "lowercase", label: "One lowercase letter" },
            { id: "uppercase", label: "One uppercase letter" },
            { id: "digit", label: "One number" },
            { id: "symbol", label: "One special character" },
        ];

        expect(evaluatePasswordRules("aB3!", rules).map((r) => r.satisfied)).toEqual([
            true,
            true,
            true,
            true,
        ]);
        expect(evaluatePasswordRules("abc", rules).map((r) => r.satisfied)).toEqual([
            true,
            false,
            false,
            false,
        ]);
    });

    it("treats an unrecognised rule id as satisfied", () => {
        // A backend that adds a rule this build does not know about must not make
        // every password unsavable in the UI; the server still rejects it.
        const result = evaluatePasswordRules("anything", [
            { id: "not_yet_implemented", label: "Something new" },
        ]);
        expect(result[0].satisfied).toBe(true);
    });

    it("preserves the backend's order and labels", () => {
        const rules = [
            { id: "digit", label: "One number" },
            MIN_LENGTH_RULE,
        ];
        expect(evaluatePasswordRules("", rules).map((r) => r.id)).toEqual([
            "digit",
            "min_length",
        ]);
        expect(evaluatePasswordRules("", rules)[1].label).toBe("At least 8 characters");
    });

    it("returns nothing to render when the policy could not be fetched", () => {
        expect(evaluatePasswordRules("anything", [])).toEqual([]);
    });
});

describe("failedRuleIds", () => {
    it("lists only the unsatisfied ids", () => {
        const rules = [
            MIN_LENGTH_RULE,
            { id: "digit", label: "One number" },
        ];
        expect(failedRuleIds("short", rules)).toEqual(["min_length", "digit"]);
        expect(failedRuleIds("longenough1", rules)).toEqual([]);
    });
});
