"""Uniform API error helpers."""
from fastapi import HTTPException


def api_error(status_code: int, code: str, message: str) -> None:
    """Raise an HTTPException whose detail matches the SDD error schema."""
    raise HTTPException(status_code=status_code, detail={"code": code, "message": message})
