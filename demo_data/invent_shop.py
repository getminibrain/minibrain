import json
import random
import sqlite3
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path

OUT = Path(__file__).parent
DATABASE = OUT / "demo_shop.sqlite"
QUESTIONS = OUT / "demo_shop_questions.jsonl"
SEED = 7
CUSTOMERS = 60
ORDERS = 420

FIRST = ("Ada", "Bram", "Cleo", "Dov", "Edda", "Finn", "Greta", "Hugo", "Isla", "Jory", "Kaia", "Lars", "Mira", "Nils")
LAST = ("Brightwell", "Corran", "Dunmore", "Elsted", "Farrow", "Gilchrist", "Hollins", "Ivers", "Jessop", "Kettle")
TOWNS = (
    ("Marrowby", "United Kingdom"),
    ("Saltmere", "United Kingdom"),
    ("Fennick Cross", "Ireland"),
    ("Oakhollow", "Ireland"),
    ("Brindle Bay", "Netherlands"),
    ("Thornwick", "Netherlands"),
    ("Hasselt Vale", "Germany"),
)
PRODUCTS = (
    ("Copper trowel", "Tools", 18.5),
    ("Ash-handled spade", "Tools", 42.0),
    ("Bypass pruners", "Tools", 24.0),
    ("Folding saw", "Tools", 31.0),
    ("Garden fork", "Tools", 39.5),
    ("Bee meadow seed mix", "Seeds", 6.5),
    ("Heirloom tomato seeds", "Seeds", 3.75),
    ("Sweet pea seeds", "Seeds", 3.25),
    ("Wildflower bombs", "Seeds", 9.0),
    ("Herb starter kit", "Seeds", 14.0),
    ("Terracotta pot 20 cm", "Pots", 8.0),
    ("Terracotta pot 30 cm", "Pots", 13.5),
    ("Glazed planter", "Pots", 36.0),
    ("Hanging basket", "Pots", 17.0),
    ("Rain barrel 200 L", "Watering", 64.0),
    ("Brass hose nozzle", "Watering", 21.0),
    ("Watering can 10 L", "Watering", 27.5),
    ("Drip irrigation kit", "Watering", 49.0),
    ("Oak garden bench", "Furniture", 189.0),
    ("Folding bistro set", "Furniture", 145.0),
    ("Hammock", "Furniture", 79.0),
    ("Potting bench", "Furniture", 129.0),
    ("Compost bin", "Supplies", 55.0),
    ("Peat-free compost 40 L", "Supplies", 11.0),
    ("Jute twine", "Supplies", 4.5),
    ("Plant labels", "Supplies", 3.0),
)
STATUSES = ("paid", "shipped", "delivered", "returned")
MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
SCHEMA = """
CREATE TABLE customers (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    town TEXT NOT NULL,
    country TEXT NOT NULL,
    joined DATE NOT NULL
);
CREATE TABLE products (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price NUMERIC NOT NULL
);
CREATE TABLE orders (
    id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers (id),
    ordered_on DATE NOT NULL,
    status TEXT NOT NULL
);
CREATE TABLE order_lines (
    order_id INTEGER NOT NULL REFERENCES orders (id),
    product_id INTEGER NOT NULL REFERENCES products (id),
    quantity INTEGER NOT NULL,
    unit_price NUMERIC NOT NULL
);
"""

Pair = tuple[str, str]


def build(path: Path, chance: random.Random) -> None:
    path.unlink(missing_ok=True)
    with sqlite3.connect(path) as connection:
        connection.executescript(SCHEMA)
        names = sorted({f"{first} {last}" for first in FIRST for last in LAST})
        people = chance.sample(names, CUSTOMERS)
        for index, name in enumerate(people, start=1):
            town, country = chance.choice(TOWNS)
            joined = date(2023, 1, 1) + timedelta(days=chance.randrange(3 * 365))
            connection.execute(
                "INSERT INTO customers VALUES (?, ?, ?, ?, ?)", (index, name, town, country, joined.isoformat())
            )
        for index, (name, category, price) in enumerate(PRODUCTS, start=1):
            connection.execute("INSERT INTO products VALUES (?, ?, ?, ?)", (index, name, category, price))
        unsold = {len(PRODUCTS), len(PRODUCTS) - 1}
        for order in range(1, ORDERS + 1):
            customer = chance.randrange(1, CUSTOMERS + 1)
            day = date(2025, 1, 1) + timedelta(days=chance.randrange(365 + 120))
            status = chance.choices(STATUSES, weights=(2, 3, 8, 1))[0]
            connection.execute("INSERT INTO orders VALUES (?, ?, ?, ?)", (order, customer, day.isoformat(), status))
            products = chance.sample([item for item in range(1, len(PRODUCTS) + 1) if item not in unsold], k=3)
            for product in products[: chance.randint(1, 3)]:
                price = PRODUCTS[product - 1][2]
                quantity = chance.choice((1, 1, 1, 2, 2, 3, 5))
                connection.execute("INSERT INTO order_lines VALUES (?, ?, ?, ?)", (order, product, quantity, price))
    with sqlite3.connect(path) as connection:
        connection.execute("VACUUM")


def lowered(name: str) -> str:
    return name[:1].lower() + name[1:]


def quoted(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


def month_key(year: int, month: int) -> str:
    return f"{year}-{month:02d}"


def customer_questions(connection: sqlite3.Connection, chance: random.Random) -> list[Pair]:
    names = [row[0] for row in connection.execute("SELECT name FROM customers ORDER BY id")]
    found: list[Pair] = []
    for name in chance.sample(names, 24):
        value = quoted(name)
        found += [
            (
                chance.choice((f"How many orders has {name} placed?", f"Number of orders from {name}?")),
                f"SELECT COUNT(*) FROM orders o JOIN customers c ON c.id = o.customer_id WHERE c.name = {value}",
            ),
            (
                chance.choice((f"How much has {name} spent in total?", f"Total spend of {name}")),
                "SELECT SUM(l.quantity * l.unit_price) FROM order_lines l JOIN orders o ON o.id = l.order_id "
                f"JOIN customers c ON c.id = o.customer_id WHERE c.name = {value}",
            ),
            (
                f"List {name}'s orders with their dates, newest first.",
                "SELECT o.id, o.ordered_on FROM orders o JOIN customers c ON c.id = o.customer_id "
                f"WHERE c.name = {value} ORDER BY o.ordered_on DESC, o.id DESC",
            ),
            (
                f"Which town does {name} live in?",
                f"SELECT town FROM customers WHERE name = {value}",
            ),
        ]
    return found


def product_questions(chance: random.Random) -> list[Pair]:
    found: list[Pair] = []
    for name, _, _ in PRODUCTS:
        value = quoted(name)
        found += [
            (
                chance.choice((f"What does the {lowered(name)} cost?", f"Price of the {lowered(name)}?")),
                f"SELECT price FROM products WHERE name = {value}",
            ),
            (
                chance.choice(
                    (f"How many units of the {lowered(name)} have we sold?", f"Units sold of the {lowered(name)}?")
                ),
                "SELECT SUM(l.quantity) FROM order_lines l JOIN products p ON p.id = l.product_id "
                f"WHERE p.name = {value}",
            ),
        ]
    for category in sorted({category for _, category, _ in PRODUCTS}):
        value = quoted(category)
        found += [
            (
                chance.choice((f"Which products are in {category.lower()}?", f"List the {category.lower()} products.")),
                f"SELECT name FROM products WHERE category = {value} ORDER BY name",
            ),
            (
                f"What is the revenue from {category.lower()}?",
                "SELECT SUM(l.quantity * l.unit_price) FROM order_lines l JOIN products p ON p.id = l.product_id "
                f"WHERE p.category = {value}",
            ),
            (
                f"What is the cheapest product in {category.lower()}?",
                f"SELECT name, price FROM products WHERE category = {value} ORDER BY price, name LIMIT 1",
            ),
        ]
    return found


def time_questions(chance: random.Random) -> list[Pair]:
    found: list[Pair] = []
    months = [(2025, month) for month in range(1, 13)] + [(2026, month) for month in range(1, 5)]
    for year, month in months:
        key = quoted(month_key(year, month))
        label = f"{MONTHS[month - 1]} {year}"
        found += [
            (
                chance.choice((f"How many orders came in during {label}?", f"Orders placed in {label}?")),
                f"SELECT COUNT(*) FROM orders WHERE strftime('%Y-%m', ordered_on) = {key}",
            ),
            (
                f"What was the revenue in {label}?",
                "SELECT SUM(l.quantity * l.unit_price) FROM order_lines l JOIN orders o ON o.id = l.order_id "
                f"WHERE strftime('%Y-%m', o.ordered_on) = {key}",
            ),
        ]
    return found


def place_questions(chance: random.Random) -> list[Pair]:
    found: list[Pair] = []
    for town, _ in TOWNS:
        value = quoted(town)
        found += [
            (
                chance.choice((f"How many customers live in {town}?", f"Customers in {town}?")),
                f"SELECT COUNT(*) FROM customers WHERE town = {value}",
            ),
            (
                f"Who are our customers in {town}?",
                f"SELECT name FROM customers WHERE town = {value} ORDER BY name",
            ),
        ]
    for country in sorted({country for _, country in TOWNS}):
        value = quoted(country)
        found += [
            (
                f"How many orders came from customers in {country}?",
                f"SELECT COUNT(*) FROM orders o JOIN customers c ON c.id = o.customer_id WHERE c.country = {value}",
            ),
            (
                f"Which customers in {country} joined in 2025?",
                f"SELECT name FROM customers WHERE country = {value} AND strftime('%Y', joined) = '2025' ORDER BY name",
            ),
        ]
    return found


def overview_questions() -> list[Pair]:
    return [
        ("How many customers do we have?", "SELECT COUNT(*) FROM customers"),
        ("How many orders have been returned?", "SELECT COUNT(*) FROM orders WHERE status = 'returned'"),
        ("How many orders are still waiting to ship?", "SELECT COUNT(*) FROM orders WHERE status = 'paid'"),
        ("Count the orders per status.", "SELECT status, COUNT(*) FROM orders GROUP BY status"),
        (
            "Which five products sold the most units?",
            "SELECT p.name, SUM(l.quantity) AS units FROM order_lines l JOIN products p ON p.id = l.product_id "
            "GROUP BY p.name ORDER BY units DESC, p.name LIMIT 5",
        ),
        (
            "Which products have never been ordered?",
            "SELECT name FROM products WHERE id NOT IN (SELECT product_id FROM order_lines)",
        ),
        (
            "Which town has the most customers?",
            "SELECT town FROM customers GROUP BY town ORDER BY COUNT(*) DESC, town LIMIT 1",
        ),
        (
            "Revenue per category, highest first.",
            "SELECT p.category, SUM(l.quantity * l.unit_price) AS revenue FROM order_lines l "
            "JOIN products p ON p.id = l.product_id GROUP BY p.category ORDER BY revenue DESC",
        ),
        (
            "Who are our three biggest customers by spend?",
            "SELECT c.name, SUM(l.quantity * l.unit_price) AS spend FROM order_lines l "
            "JOIN orders o ON o.id = l.order_id JOIN customers c ON c.id = o.customer_id "
            "GROUP BY c.name ORDER BY spend DESC, c.name LIMIT 3",
        ),
        ("What is the average product price?", "SELECT AVG(price) FROM products"),
        ("What is the most expensive product?", "SELECT name FROM products ORDER BY price DESC LIMIT 1"),
        (
            "How many customers have never ordered?",
            "SELECT COUNT(*) FROM customers WHERE id NOT IN (SELECT customer_id FROM orders)",
        ),
        (
            "What is the average number of lines per order?",
            "SELECT AVG(lines) FROM (SELECT COUNT(*) AS lines FROM order_lines GROUP BY order_id)",
        ),
        ("When was the first order placed?", "SELECT MIN(ordered_on) FROM orders"),
        ("When was the latest order placed?", "SELECT MAX(ordered_on) FROM orders"),
    ]


def returns_rows(connection: sqlite3.Connection, sql: str) -> bool:
    rows = connection.execute(sql).fetchall()
    return bool(rows) and any(value is not None for row in rows for value in row)


def questions(path: Path, chance: random.Random) -> list[dict[str, str]]:
    with sqlite3.connect(path) as connection:
        makers: list[Callable[[], list[Pair]]] = [
            lambda: customer_questions(connection, chance),
            lambda: product_questions(chance),
            lambda: time_questions(chance),
            lambda: place_questions(chance),
            overview_questions,
        ]
        pairs = [pair for maker in makers for pair in maker()]
        kept = {question: sql for question, sql in pairs if returns_rows(connection, sql)}
    rows = [{"question": question, "sql": sql} for question, sql in kept.items()]
    chance.shuffle(rows)
    return rows


def main() -> None:
    chance = random.Random(SEED)
    build(DATABASE, chance)
    rows = questions(DATABASE, chance)
    QUESTIONS.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))
    print(f"demo_shop.sqlite={DATABASE.stat().st_size} bytes demo_shop_questions={len(rows)}")


if __name__ == "__main__":
    main()
