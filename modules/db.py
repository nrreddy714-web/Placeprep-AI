
import os
import mysql.connector
from dotenv import load_dotenv

load_dotenv()


def get_db_connection():
    try:
        db_config = {
            "host": os.getenv("DB_HOST"),
            "port": int(os.getenv("DB_PORT", 3306)),
            "user": os.getenv("DB_USER"),
            "password": os.getenv("DB_PASSWORD"),
            "database": os.getenv("DB_NAME")
        }

        # Enable SSL when connecting to TiDB Cloud
        ssl_ca = os.getenv("DB_SSL_CA")

        if ssl_ca:
            db_config.update({
                "ssl_ca": ssl_ca,
                "ssl_verify_cert": True,
                "ssl_verify_identity": True
            })

        connection = mysql.connector.connect(**db_config)

        return connection

    except mysql.connector.Error as error:
        print(f"Database connection error: {error}")
        return None
