"""Password hashing. Runs in the API process only: the plain password never reaches Temporal."""

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

MIN_PASSWORD_LENGTH = 5
# Bounds the hashing work an attacker can ask for.
MAX_PASSWORD_LENGTH = 128

# argon2id with a random salt per hash; the parameters and salt are stored in the hash string.
_hasher = PasswordHasher()


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str, password: str) -> bool:
    try:
        return _hasher.verify(password_hash, password)
    except (VerificationError, InvalidHashError):
        return False
