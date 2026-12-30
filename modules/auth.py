
from werkzeug.security import generate_password_hash, check_password_hash
from modules.db import get_db_connection


# ==================================================
# BRUTE-FORCE PROTECTION SETTINGS
# ==================================================

MAX_LOGIN_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


# ==================================================
# CREATE LOGIN ATTEMPTS TABLE
# ==================================================

def ensure_login_attempts_table(cursor):
    cursor.execute("""
        CREATE TABLE IF NOT EXISTS login_attempts (
            email VARCHAR(255) PRIMARY KEY,
            failed_attempts INT NOT NULL DEFAULT 0,
            locked_until DATETIME NULL,
            last_attempt DATETIME NOT NULL
                DEFAULT CURRENT_TIMESTAMP
        )
    """)


# ==================================================
# CHECK ACCOUNT LOCK STATUS
# ==================================================

def get_account_lock_remaining(email):

    if not email:
        return 0

    email = email.strip().lower()

    connection = get_db_connection()

    if not connection:
        return 0

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        ensure_login_attempts_table(cursor)
        connection.commit()

        cursor.execute("""
            SELECT GREATEST(
                TIMESTAMPDIFF(
                    SECOND,
                    UTC_TIMESTAMP(),
                    locked_until
                ),
                0
            ) AS remaining_seconds
            FROM login_attempts
            WHERE email = %s
              AND locked_until IS NOT NULL
              AND locked_until > UTC_TIMESTAMP()
            LIMIT 1
        """, (email,))

        result = cursor.fetchone()

        if result:
            return int(result["remaining_seconds"] or 0)

        return 0

    except Exception as error:
        print("Account lock check error:", error)
        return 0

    finally:
        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# RECORD FAILED LOGIN ATTEMPT
# ==================================================

def record_failed_attempt(cursor, email):

    cursor.execute("""
        INSERT INTO login_attempts (
            email,
            failed_attempts,
            locked_until,
            last_attempt
        )
        VALUES (
            %s,
            1,
            NULL,
            UTC_TIMESTAMP()
        )
        ON DUPLICATE KEY UPDATE

            failed_attempts = CASE
                WHEN locked_until IS NOT NULL
                     AND locked_until > UTC_TIMESTAMP()
                THEN failed_attempts
                ELSE failed_attempts + 1
            END,

            locked_until = CASE
                WHEN locked_until IS NOT NULL
                     AND locked_until > UTC_TIMESTAMP()
                THEN locked_until

                WHEN failed_attempts >= %s
                THEN DATE_ADD(
                    UTC_TIMESTAMP(),
                    INTERVAL %s MINUTE
                )

                ELSE NULL
            END,

            last_attempt = UTC_TIMESTAMP()
    """, (
        email,
        MAX_LOGIN_ATTEMPTS,
        LOCKOUT_MINUTES
    ))


# ==================================================
# CHECK WHETHER ACCOUNT IS LOCKED
# ==================================================

def is_account_locked(cursor, email):

    cursor.execute("""
        SELECT email
        FROM login_attempts
        WHERE email = %s
          AND locked_until IS NOT NULL
          AND locked_until > UTC_TIMESTAMP()
        LIMIT 1
    """, (email,))

    return cursor.fetchone() is not None


# ==================================================
# RESET FAILED LOGIN ATTEMPTS
# ==================================================

def reset_failed_attempts(cursor, email):

    cursor.execute("""
        DELETE FROM login_attempts
        WHERE email = %s
    """, (email,))


# ==================================================
# REGISTER USER
# ==================================================

def register_user(
    username,
    email,
    password,
    role="STUDENT",
    *,
    allow_privileged=False
):

    if not username or not email or not password:
        return False, "All fields are required."

    username = username.strip()
    email = email.strip().lower()

    if not username or not email:
        return False, "Username and email are required."

    role = str(role).strip().upper()

    if allow_privileged:
        allowed_roles = (
            "ADMIN",
            "STUDENT",
            "PLACEMENT_OFFICER"
        )
    else:
        allowed_roles = ("STUDENT",)

    if role not in allowed_roles:
        return False, "Invalid user role."

    if len(password) < 8:
        return False, "Password must contain at least 8 characters."

    connection = get_db_connection()

    if not connection:
        return False, "Database connection failed."

    cursor = None

    try:
        cursor = connection.cursor()

        password_hash = generate_password_hash(password)

        cursor.execute("""
            INSERT INTO users
            (username, email, password_hash, role)
            VALUES (%s, %s, %s, %s)
        """, (
            username,
            email,
            password_hash,
            role
        ))

        connection.commit()

        return True, "User registered successfully."

    except Exception as error:
        connection.rollback()
        print("Registration error:", error)
        return False, "Unable to register account. Please try again."

    finally:
        if cursor:
            cursor.close()

        connection.close()


# ==================================================
# AUTHENTICATE USER WITH BRUTE-FORCE PROTECTION
# ==================================================

def authenticate_user(email, password):

    if not email or not password:
        return None

    email = email.strip().lower()

    connection = get_db_connection()

    if not connection:
        return None

    cursor = None

    try:
        cursor = connection.cursor(dictionary=True)

        ensure_login_attempts_table(cursor)
        connection.commit()

        # Block locked accounts.
        if is_account_locked(cursor, email):
            return None

        # Find user.
        cursor.execute("""
            SELECT
                user_id,
                username,
                email,
                password_hash,
                role,
                is_active
            FROM users
            WHERE email = %s
            LIMIT 1
        """, (email,))

        user = cursor.fetchone()

        # Invalid or inactive account.
        if not user or not user["is_active"]:

            record_failed_attempt(cursor, email)
            connection.commit()

            return None

        # Verify password.
        if check_password_hash(
            user["password_hash"],
            password
        ):

            reset_failed_attempts(cursor, email)
            connection.commit()

            user.pop("password_hash", None)

            return user

        # Record incorrect password.
        record_failed_attempt(cursor, email)
        connection.commit()

        return None

    except Exception as error:
        connection.rollback()
        print("Authentication/security error:", error)
        return None

    finally:
        if cursor:
            cursor.close()

        connection.close()
