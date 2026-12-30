import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from modules.db import get_db_connection

connection = get_db_connection()

if connection and connection.is_connected():
    print("SUCCESS: PlacePrep AI connected to MySQL!")
    print("Database:", connection.database)
    connection.close()
else:
    print("FAILED: Database connection unsuccessful.")