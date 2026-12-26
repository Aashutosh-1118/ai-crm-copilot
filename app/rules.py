"""Deterministic business rules. No LLM here: same input, same answer."""
import hashlib


def normalise(text: str) -> str:
    """Lower-case and collapse spaces so trivial differences do not matter."""
    return " ".join(text.split()).lower()


def contact_key(email: str) -> str:
    """Identify a contact without storing the email address itself."""
    return hashlib.sha256(normalise(email).encode("utf-8")).hexdigest()


def enquiry_key(email: str, message: str) -> str:
    """Identify one enquiry: the same contact sending the same message."""
    combined = f"{normalise(email)}\n{normalise(message)}"
    return hashlib.sha256(combined.encode("utf-8")).hexdigest()
