import os
import psycopg

conn = psycopg.connect(
    host=os.getenv("DB_HOST", "localhost"),
    port=os.getenv("DB_PORT", "5432"),
    dbname=os.getenv("DB_NAME"),
    user=os.getenv("DB_USER"),
    password=os.getenv("DB_PASSWORD")
)

print("Successfully connected to PostgreSQL!")

with conn.cursor() as cur:
    cur.execute("""
        CREATE TABLE IF NOT EXISTS test_data (
            id SERIAL PRIMARY KEY,
            message TEXT
        )
    """)

    cur.execute(
        "INSERT INTO test_data (message) VALUES (%s)",
        ("India Air Quality Project",)
    )

    cur.execute("SELECT * FROM test_data")
    print(cur.fetchall())

conn.commit()
conn.close()