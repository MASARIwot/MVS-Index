"""Print an Argon2id hash for ADMIN_PASSWORD_HASH. The password is read from stdin."""

from getpass import getpass

from argon2 import PasswordHasher


def main() -> None:
    password = getpass("Admin password: ")
    confirm = getpass("Repeat password: ")
    if password != confirm:
        raise SystemExit("passwords do not match")
    if not password:
        raise SystemExit("password must not be empty")
    print(PasswordHasher().hash(password))


if __name__ == "__main__":
    main()
