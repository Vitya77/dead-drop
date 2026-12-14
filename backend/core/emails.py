def canonicalize_email(email: str) -> str:
    """Return the canonical identity form of an email address.

    :param email: Email address as entered by a person.
    :returns: The address trimmed and lower-cased; provider aliases are not inferred.
    """
    return email.strip().lower()
