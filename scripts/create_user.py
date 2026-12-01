"""Create or update a local user:  python scripts/create_user.py <username> <role: viewer|reviewer|admin>
The password is typed at a hidden prompt (never pass it on the command line)."""
import getpass
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from modules import auth  # noqa: E402


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    user, role = sys.argv[1], sys.argv[2]
    pw = getpass.getpass("Password (min 10 chars): ")
    if pw != getpass.getpass("Repeat password: "):
        sys.exit("Passwords do not match.")
    auth.create_user(user, pw, role)
    print(f"User '{user}' saved with role '{role}'.")


if __name__ == "__main__":
    main()
