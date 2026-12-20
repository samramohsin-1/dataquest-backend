# File: dataquest-backend/load_sql.py
import pyodbc
import json

# Updated to match your SQL Server instance
SERVER_NAME = r'localhost\SQLEXPRESS' 

def load_data_to_sql():
    # Connect to SQL Server (master database first to create our DB)
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER_NAME};DATABASE=master;Trusted_Connection=yes;'
    
    try:
        conn = pyodbc.connect(conn_str, autocommit=True)
        cursor = conn.cursor()
        print("Connected to SQL Server successfully!")
    except Exception as e:
        print(f"Failed to connect. Check your SERVER_NAME. Error: {e}")
        return

    # 1. Create Database
    cursor.execute("IF NOT EXISTS (SELECT * FROM sys.databases WHERE name = 'DataQuestDB') CREATE DATABASE DataQuestDB")
    
    # Switch to the new database
    conn.close()
    conn_str = f'DRIVER={{ODBC Driver 17 for SQL Server}};SERVER={SERVER_NAME};DATABASE=DataQuestDB;Trusted_Connection=yes;'
    conn = pyodbc.connect(conn_str, autocommit=True)
    cursor = conn.cursor()

    # 2. Create Table
    cursor.execute("""
        IF OBJECT_ID('dbo.CityData', 'U') IS NULL
        CREATE TABLE dbo.CityData (
            id INT PRIMARY KEY,
            cityName NVARCHAR(100),
            category NVARCHAR(100),
            activityName NVARCHAR(200),
            rating FLOAT,
            latitude FLOAT,
            longitude FLOAT,
            timestamp DATETIME2
        )
    """)
    print("Table 'CityData' created/verified.")

    # 3. Read JSON data
    with open("citydata.json", "r") as f:
        data = json.load(f)

    print(f"Loaded {len(data)} records from JSON. Inserting into SQL Server (this may take a moment)...")

    # 4. Insert Data
    insert_query = """
        INSERT INTO dbo.CityData (id, cityName, category, activityName, rating, latitude, longitude, timestamp)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """
    
    values = [
        (row["id"], row["cityName"], row["category"], row["activityName"], row["rating"], row["latitude"], row["longitude"], row["timestamp"]) 
        for row in data
    ]
    
    # Clear existing data just in case
    cursor.execute("DELETE FROM dbo.CityData")
    
    # Bulk insert
    cursor.executemany(insert_query, values)
    print("Successfully inserted all records into SQL Server!")

    conn.close()

if __name__ == "__main__":
    load_data_to_sql()