"""The password policy, in one place.

Before this module the only rule in the codebase was a bare `len(v) < 8` on
SignupRequest, with a hand-written copy of the same check in the signup page.
Change-password needs the identical rules plus a machine-readable description of
them (the profile form renders a "Password must contain" checklist), so both
live here and every caller derives from PASSWORD_RULES.

To change the policy, edit PASSWORD_RULES. Nothing else needs touching: the
signup validator, the change-password route and the UI checklist are all
generated from it.

Known duplication: alembic revision c8a3f5b21e74 carries a frozen copy of the
minimum length, because migrations in this repository must not import
application code. It only guards a bootstrap environment variable.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

# bcrypt (see api/utils/auth.py) truncates or rejects beyond 72 bytes, so a
# longer password would be silently weakened. Cap it and say so.
MAX_PASSWORD_BYTES = 72

MIN_PASSWORD_LENGTH = 8


@dataclass(frozen=True)
class PasswordRule:
    # Stable identifier — the UI keys its checklist rows on this, so renaming one
    # is a breaking change for the frontend.
    id: str
    # Human-readable requirement, shown verbatim in the UI checklist.
    label: str
    predicate: Callable[[str], bool]


# ENTICCP-8031's rule set, taken from the Figma design's checklist. The order and
# the labels are the design's, because the UI renders them verbatim.
PASSWORD_RULES: tuple[PasswordRule, ...] = (
    PasswordRule(
        id="min_length",
        label=f"{MIN_PASSWORD_LENGTH} or more characters",
        predicate=lambda pw: len(pw) >= MIN_PASSWORD_LENGTH,
    ),
    PasswordRule(
        id="digit",
        label="At least 1 number",
        predicate=lambda pw: bool(re.search(r"\d", pw)),
    ),
    PasswordRule(
        id="uppercase",
        label="At least 1 uppercase letter",
        predicate=lambda pw: bool(re.search(r"[A-Z]", pw)),
    ),
    PasswordRule(
        id="symbol",
        label="At least 1 special character",
        predicate=lambda pw: bool(re.search(r"[^A-Za-z0-9]", pw)),
    ),
)

# Signup deliberately keeps the weaker, historical rule instead of PASSWORD_RULES.
#
# Not an oversight: signup is being removed altogether — accounts will be created
# by a global admin through User Management — so tightening a flow that is about
# to disappear would only invalidate existing fixtures and lock out anyone
# mid-registration for no benefit. Delete this tuple along with the route.
SIGNUP_PASSWORD_RULES: tuple[PasswordRule, ...] = (PASSWORD_RULES[0],)


class PasswordPolicyError(ValueError):
    """Raised when a password fails the policy.

    `failed_rule_ids` lets a caller tell the client precisely which requirements
    were missed, rather than only the first one.
    """

    def __init__(self, message: str, failed_rule_ids: list[str]):
        super().__init__(message)
        self.failed_rule_ids = failed_rule_ids


def evaluate_password(password: str) -> dict[str, bool]:
    """Return {rule_id: satisfied} for every rule.

    Used to drive the checklist; never raises, so a caller can show live
    feedback while the user is still typing.
    """
    return {rule.id: rule.predicate(password) for rule in PASSWORD_RULES}


def describe_rules() -> list[dict[str, str]]:
    """The rules as plain data, for serving to the UI."""
    return [{"id": rule.id, "label": rule.label} for rule in PASSWORD_RULES]


def validate_password(
    password: str, rules: tuple[PasswordRule, ...] = PASSWORD_RULES
) -> None:
    """Raise PasswordPolicyError unless the password satisfies every rule."""
    if len(password.encode("utf-8")) > MAX_PASSWORD_BYTES:
        raise PasswordPolicyError(
            f"Password must be at most {MAX_PASSWORD_BYTES} bytes",
            ["max_bytes"],
        )

    failed = [rule for rule in rules if not rule.predicate(password)]
    if failed:
        raise PasswordPolicyError(
            "Password does not meet the requirements: "
            + "; ".join(rule.label for rule in failed),
            [rule.id for rule in failed],
        )
