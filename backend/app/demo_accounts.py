"""Demo accounts whose passwords are public.

The six users `seed.py` creates; their passwords are printed on the login page
and in a public repository, so nobody may change them. Kept in code rather than
an environment variable: it is the same list as the login page and `seed.py`,
and changes together with them. See docs/change-password.md section 4.
"""

DEMO_ACCOUNT_EMAILS = frozenset(
    {
        "admin@crm.com",
        "sarah@crm.com",
        "james@crm.com",
        "ryan@crm.com",
        "emma@crm.com",
        "marcus@crm.com",
    }
)


def is_demo_account(email: str) -> bool:
    return email.lower() in DEMO_ACCOUNT_EMAILS
