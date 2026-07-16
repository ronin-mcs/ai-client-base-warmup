import hashlib
import hmac
import os
from dataclasses import dataclass

import phonenumbers
from cryptography.fernet import Fernet
from phonenumbers import NumberParseException, PhoneNumberFormat, timezone


class PhoneValidationError(ValueError):
    pass


class PhoneSecurityConfigError(RuntimeError):
    pass


@dataclass(frozen=True)
class SecuredPhone:
    encrypted: str
    hash: str
    region: str | None
    timezone: str | None


def secure_phone(raw_phone: str, default_region: str = "KZ") -> SecuredPhone:
    normalized_phone = normalize_phone(raw_phone, default_region=default_region)

    return SecuredPhone(
        encrypted=encrypt_phone(normalized_phone),
        hash=hash_phone(normalized_phone),
        region=get_phone_region(normalized_phone),
        timezone=get_phone_timezone(normalized_phone),
    )


def normalize_phone(raw_phone: str, default_region: str = "KZ") -> str:
    try:
        parsed = phonenumbers.parse(raw_phone, default_region)
    except NumberParseException as exc:
        raise PhoneValidationError("Invalid phone number") from exc

    if not phonenumbers.is_valid_number(parsed):
        raise PhoneValidationError("Invalid phone number")

    return phonenumbers.format_number(parsed, PhoneNumberFormat.E164)


def hash_phone(normalized_phone: str) -> str:
    secret = _get_phone_hash_secret()
    return hmac.new(
        key=secret.encode(),
        msg=normalized_phone.encode(),
        digestmod=hashlib.sha256,
    ).hexdigest()


def encrypt_phone(normalized_phone: str) -> str:
    return _get_fernet().encrypt(normalized_phone.encode()).decode()


def decrypt_phone(encrypted_phone: str) -> str:
    return _get_fernet().decrypt(encrypted_phone.encode()).decode()


def get_phone_region(normalized_phone: str) -> str | None:
    parsed = phonenumbers.parse(normalized_phone, None)
    return phonenumbers.region_code_for_number(parsed)


def get_phone_timezone(normalized_phone: str) -> str | None:
    parsed = phonenumbers.parse(normalized_phone, None)
    timezones = timezone.time_zones_for_number(parsed)
    if not timezones:
        return None
    return ",".join(timezones)


def _get_fernet() -> Fernet:
    key = (os.getenv("PHONE_ENCRYPTION_KEY") or "").strip()
    if not key:
        raise PhoneSecurityConfigError("PHONE_ENCRYPTION_KEY is required")

    try:
        return Fernet(key.encode())
    except (TypeError, ValueError) as exc:
        raise PhoneSecurityConfigError(
            "PHONE_ENCRYPTION_KEY must be a valid Fernet key"
        ) from exc


def _get_phone_hash_secret() -> str:
    secret = (os.getenv("PHONE_HASH_SECRET") or "").strip()
    if not secret:
        raise PhoneSecurityConfigError("PHONE_HASH_SECRET is required")
    return secret


def validate_phone_security_config() -> None:
    _get_phone_hash_secret()
    _get_fernet()
