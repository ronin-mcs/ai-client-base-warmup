from typing import NoReturn

from fastapi import HTTPException, status


def not_implemented() -> NoReturn:
    """Mark a route whose application service has not been written yet."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Endpoint contract exists, but its business logic is not implemented yet",
    )

