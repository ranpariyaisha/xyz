import pyodbc
import os
from dotenv import load_dotenv

load_dotenv()

def get_db_connection():
    try:
        server = os.getenv('DB_SERVER', 'localhost\\SQLEXPRESS')
        database = os.getenv('DB_NAME', 'health_record_db')
        driver = os.getenv('DB_DRIVER', '{ODBC Driver 17 for SQL Server}')
        trusted = os.getenv('DB_TRUSTED_CONNECTION', 'yes').lower() == 'yes'
        
        if trusted:
            conn_str = f"DRIVER={driver};SERVER={server};DATABASE={database};Trusted_Connection=yes;"
        else:
            user = os.getenv('DB_USER', '')
            password = os.getenv('DB_PASSWORD', '')
            conn_str = f"DRIVER={driver};SERVER={server};DATABASE={database};UID={user};PWD={password};"

        connection = pyodbc.connect(conn_str)
        return connection
    except Exception as e:
        print(f"Error connecting to SQL Server database: {e}")
        return None
