import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet

from app.services.phone_security import (
    PhoneSecurityConfigError,
    decrypt_phone,
    encrypt_phone,
    hash_phone,
    validate_phone_security_config,
)


class PhoneSecurityConfigTest(unittest.TestCase):
    def test_hash_secret_is_required(self) -> None:
        with patch.dict(
            os.environ,
            {"PHONE_ENCRYPTION_KEY": Fernet.generate_key().decode()},
            clear=True,
        ):
            with self.assertRaisesRegex(PhoneSecurityConfigError, "PHONE_HASH_SECRET"):
                validate_phone_security_config()

    def test_encryption_key_is_required(self) -> None:
        with patch.dict(os.environ, {"PHONE_HASH_SECRET": "test-secret"}, clear=True):
            with self.assertRaisesRegex(PhoneSecurityConfigError, "PHONE_ENCRYPTION_KEY"):
                validate_phone_security_config()

    def test_encryption_key_must_be_valid_fernet_key(self) -> None:
        with patch.dict(
            os.environ,
            {
                "PHONE_HASH_SECRET": "test-secret",
                "PHONE_ENCRYPTION_KEY": "not-a-fernet-key",
            },
            clear=True,
        ):
            with self.assertRaisesRegex(PhoneSecurityConfigError, "valid Fernet key"):
                validate_phone_security_config()

    def test_configured_secrets_encrypt_and_hash_phone(self) -> None:
        with patch.dict(
            os.environ,
            {
                "PHONE_HASH_SECRET": "test-secret",
                "PHONE_ENCRYPTION_KEY": Fernet.generate_key().decode(),
            },
            clear=True,
        ):
            validate_phone_security_config()
            encrypted = encrypt_phone("+77272345680")
            self.assertEqual(decrypt_phone(encrypted), "+77272345680")
            self.assertEqual(len(hash_phone("+77272345680")), 64)


if __name__ == "__main__":
    unittest.main()
