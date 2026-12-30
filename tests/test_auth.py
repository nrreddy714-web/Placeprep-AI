
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.auth import register_user, authenticate_user

print("=== PlacePrep AI Authentication Test ===")

username = input("Enter test username: ")
email = input("Enter test email: ")
password = input("Enter test password: ")

success, message = register_user(
    username,
    email,
    password,
    "STUDENT"
)

print("\nRegistration:", message)

if success:
    print("Registration: SUCCESS")

    user = authenticate_user(email, password)

    if user:
        print("Login: SUCCESS")
        print("Username:", user["username"])
        print("Role:", user["role"])
    else:
        print("Login: FAILED")
else:
    print("Registration: FAILED")
    print("Reason:", message)
