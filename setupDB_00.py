import os
import random
from datetime import datetime, timedelta

import psycopg2
from psycopg2.extensions import ISOLATION_LEVEL_AUTOCOMMIT

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

DB_HOST     = os.getenv("DB_HOST", "localhost")
DB_PORT     = int(os.getenv("DB_PORT", "5432"))
DB_USER     = os.getenv("DB_USER", "postgres")
DB_PASSWORD = os.getenv("DB_PASSWORD", "")
DB_NAME     = os.getenv("DB_NAME", "analyst_demo")

def _admin_conn():
    """Connect to the default 'postgres' database to create our DB."""
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database="postgres",
    )

def _app_conn():
    """Connect to the analyst_demo database."""
    return psycopg2.connect(
        host=DB_HOST, port=DB_PORT,
        user=DB_USER, password=DB_PASSWORD,
        database=DB_NAME,
    )

# ---------------------------------------------------------------------------
# Create Database
# ---------------------------------------------------------------------------

def create_database():
    conn = _admin_conn()
    conn.set_isolation_level(ISOLATION_LEVEL_AUTOCOMMIT)
    cur = conn.cursor()

    cur.execute(f"SELECT 1 FROM pg_database WHERE datname = '{DB_NAME}'")
    if cur.fetchone():
        print(f"  Database '{DB_NAME}' already exists — skipping creation.")
    else:
        cur.execute(f"CREATE DATABASE {DB_NAME}")
        print(f"Created database '{DB_NAME}'.")

    cur.close()
    conn.close()

# ---------------------------------------------------------------------------
# Create Tables
# ---------------------------------------------------------------------------

DDL = """
DROP TABLE IF EXISTS order_items, orders, products, customers CASCADE;
 
CREATE TABLE customers (
    id          SERIAL PRIMARY KEY,
    name        VARCHAR(100)  NOT NULL,
    email       VARCHAR(100)  NOT NULL UNIQUE,
    city        VARCHAR(50),
    country     VARCHAR(50),
    signup_date DATE,
    tier        VARCHAR(20)   CHECK (tier IN ('bronze','silver','gold'))
);
 
CREATE TABLE products (
    id       SERIAL PRIMARY KEY,
    name     VARCHAR(100)   NOT NULL,
    category VARCHAR(50),
    price    NUMERIC(10,2)  NOT NULL,
    cost     NUMERIC(10,2)  NOT NULL,
    stock    INTEGER        NOT NULL DEFAULT 0
);
 
CREATE TABLE orders (
    id            SERIAL PRIMARY KEY,
    customer_id   INTEGER REFERENCES customers(id),
    order_date    DATE,
    status        VARCHAR(20)  CHECK (status IN ('completed','refunded','pending')),
    shipping_city VARCHAR(50)
);
 
CREATE TABLE order_items (
    id         SERIAL PRIMARY KEY,
    order_id   INTEGER       REFERENCES orders(id),
    product_id INTEGER       REFERENCES products(id),
    quantity   INTEGER       NOT NULL DEFAULT 1,
    unit_price NUMERIC(10,2) NOT NULL
);
"""
 
def create_tables(conn):
    with conn.cursor() as cur:
        cur.execute(DDL)
    conn.commit()
    print("Tables created.")

CITIES_COUNTRIES = {
    "New York":     "USA",
    "Los Angeles":  "USA",
    "Chicago":      "USA",
    "London":       "UK",
    "Manchester":   "UK",
    "Toronto":      "Canada",
    "Vancouver":    "Canada",
    "Sydney":       "Australia",
    "Melbourne":    "Australia",
    "Berlin":       "Germany",
    "Munich":       "Germany",
    "Tokyo":        "Japan",
    "Paris":        "France",
    "Dubai":        "UAE",
    "Singapore":    "Singapore",
}
 
PRODUCT_CATALOG = [

    ("Laptop Pro 15",       "Electronics",  1299.99,  780.00, 120),
    ("Wireless Mouse",      "Electronics",    39.99,   11.00, 600),
    ("USB-C Hub 7-in-1",    "Electronics",    64.99,   20.00, 400),
    ("Mechanical Keyboard", "Electronics",   149.99,   58.00, 250),
    ('Monitor 27"',         "Electronics",   449.99,  240.00,  80),
    ("Webcam HD 1080p",     "Electronics",    89.99,   32.00, 300),
    ("Headphones Pro",      "Electronics",   249.99,   98.00, 150),
    ("Office Chair Ergo",   "Furniture",     399.99,  175.00,  45),
    ("Standing Desk",       "Furniture",     699.99,  290.00,  25),
    ("Desk Lamp LED",       "Furniture",      49.99,   14.00, 500),
    ("Notebook Set (3pk)",  "Stationery",     14.99,    3.00, 1200),
    ("Pen Pack (10pk)",     "Stationery",      9.99,    2.00, 2500),
    ("Travel Mug",          "Kitchen",        24.99,    6.00,  900),
    ("Water Bottle 1L",     "Kitchen",        29.99,    7.50,  700),
    ("Laptop Backpack",     "Accessories",    79.99,   28.00,  350),
]
 
 
def seed_data(conn):
    random.seed(42)
    cur = conn.cursor()
 
    # ---- customers ----
    cities   = list(CITIES_COUNTRIES.keys())
    tiers    = ["bronze", "silver", "gold"]
    start    = datetime(2022, 1, 1)
 
    customers = []
    for i in range(1, 201):
        city    = random.choice(cities)
        country = CITIES_COUNTRIES[city]
        signup  = (start + timedelta(days=random.randint(0, 900))).date()
        tier    = random.choices(tiers, weights=[60, 30, 10])[0]
        customers.append((
            f"Customer {i:03d}",
            f"customer{i:03d}@example.com",
            city, country, signup, tier,
        ))
 
    cur.executemany(
        "INSERT INTO customers (name, email, city, country, signup_date, tier) "
        "VALUES (%s, %s, %s, %s, %s, %s)",
        customers,
    )
    print(f"Inserted {len(customers)} customers.")
     
    # ---- products ----
    cur.executemany(
        "INSERT INTO products (name, category, price, cost, stock) "
        "VALUES (%s, %s, %s, %s, %s)",
        PRODUCT_CATALOG,
    )
    print(f"Inserted {len(PRODUCT_CATALOG)} products.")
 
    # ---- orders ----
    order_start   = datetime(2023, 1, 1)
    statuses      = ["completed"] * 7 + ["refunded"] * 2 + ["pending"] * 1
    orders        = []
    for _ in range(1000):
        customer_id   = random.randint(1, 200)
        order_date    = (order_start + timedelta(days=random.randint(0, 729))).date()
        status        = random.choice(statuses)
        shipping_city = random.choice(cities)
        orders.append((customer_id, order_date, status, shipping_city))
 
    cur.executemany(
        "INSERT INTO orders (customer_id, order_date, status, shipping_city) "
        "VALUES (%s, %s, %s, %s)",
        orders,
    )
    print(f"Inserted {len(orders)} orders.")
 
    # ---- order_items ----
    
    cur.execute("SELECT id FROM orders ORDER BY id")
    order_ids = [row[0] for row in cur.fetchall()]
 
    items = []
    for order_id in order_ids:
        n_items    = random.randint(1, 4)
        product_ids = random.sample(range(1, len(PRODUCT_CATALOG) + 1), n_items)
        for pid in product_ids:
            price    = PRODUCT_CATALOG[pid - 1][2]   # list price
            quantity = random.randint(1, 3)
            items.append((order_id, pid, quantity, price))
 
    cur.executemany(
        "INSERT INTO order_items (order_id, product_id, quantity, unit_price) "
        "VALUES (%s, %s, %s, %s)",
        items,
    )
    print(f"Inserted {len(items)} order items.")
 
    conn.commit()
    cur.close()

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    print(f"\nSetting up '{DB_NAME}' on {DB_HOST}:{DB_PORT} ...\n")
    create_database()
 
    conn = _app_conn()
    try:
        create_tables(conn)
        seed_data(conn)
    finally:
        conn.close()
 
    print(f"\nDone!  Connect with:  psql -h {DB_HOST} -U {DB_USER} -d {DB_NAME}\n")

if __name__ == "__main__":
    main()