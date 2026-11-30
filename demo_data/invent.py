import json
import random
from collections.abc import Callable
from datetime import date, timedelta
from pathlib import Path
from typing import Any

OUT = Path(__file__).parent
SEED = 7
INVOICES = 300

VENDORS = (
    "Lark & Finch Stationers",
    "Northgate Tile Works",
    "Pemberly Office Supply",
    "Quillon Print Studio",
    "Harrow Vale Catering",
    "Brightwater Paper Co.",
    "Ostrander Facilities",
    "Kettlewell Couriers",
    "Marlowe IT Services",
    "Fennick Cleaning Ltd",
    "Saltmarsh Furniture",
    "Thistledown Events",
)
CURRENCIES = (("EUR", "€"), ("GBP", "£"), ("USD", "$"))
SENDERS = ("Mara", "Tobias", "Ines", "Kofi", "Ruth", "Anders", "Leila", "Pavel")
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


def long_date(day: date) -> str:
    return f"{day.day} {MONTHS[day.month - 1]} {day.year}"


def slashed_date(day: date) -> str:
    return f"{day.day:02d}/{day.month:02d}/{day.year}"


def money(amount: float, grouped: bool) -> str:
    return f"{amount:,.2f}" if grouped else f"{amount:.2f}"


Invoice = dict[str, Any]
Writer = Callable[[Invoice, random.Random], str]


def due_text(invoice: Invoice, chance: random.Random) -> str:
    day = date.fromisoformat(invoice["due_date"])
    return chance.choice((long_date, slashed_date, date.isoformat))(day)


def po_line(invoice: Invoice, before: str) -> str:
    return f"{before}{invoice['purchase_order']}" if invoice["purchase_order"] else ""


def email(invoice: Invoice, chance: random.Random) -> str:
    due = f" Payment is due by {due_text(invoice, chance)}." if invoice["due_date"] else ""
    po = po_line(invoice, " It covers purchase order ")
    po = f"{po}." if po else ""
    return (
        f"Hi accounts team, please find attached invoice {invoice['invoice_number']} from {invoice['vendor']} for "
        f"{invoice['total_text']} {invoice['currency']}.{due}{po} Thanks, {chance.choice(SENDERS)}"
    )


def header(invoice: Invoice, chance: random.Random) -> str:
    lines = [
        invoice["vendor"].upper(),
        f"Invoice no. {invoice['invoice_number']}",
        po_line(invoice, "Your ref: "),
        f"Amount due: {invoice['symbol']}{invoice['total_text']}",
        f"Due date: {due_text(invoice, chance)}" if invoice["due_date"] else "Payment terms: on receipt",
    ]
    return "\n".join(line for line in lines if line)


def reminder(invoice: Invoice, chance: random.Random) -> str:
    due = f", which fell due on {due_text(invoice, chance)}," if invoice["due_date"] else ""
    po = po_line(invoice, " (")
    po = f"{po})" if po else ""
    return (
        f"Friendly reminder from {invoice['vendor']}: invoice {invoice['invoice_number']}{po} for "
        f"{invoice['symbol']}{invoice['total_text']}{due} is still open."
    )


def note(invoice: Invoice, chance: random.Random) -> str:
    due = f" due {due_text(invoice, chance)}" if invoice["due_date"] else " with no due date given"
    po = po_line(invoice, ", against PO ")
    return (
        f"Logged {invoice['vendor']} bill #{invoice['invoice_number']}{po}: total {invoice['currency']} "
        f"{invoice['total_text']}{due}."
    )


WRITERS: tuple[Writer, ...] = (email, header, reminder, note)


def invoice_of(chance: random.Random) -> Invoice:
    currency, symbol = chance.choice(CURRENCIES)
    total = round(chance.uniform(40, 9800), 2)
    issued = date(2026, 1, 5) + timedelta(days=chance.randrange(300))
    due = issued + timedelta(days=chance.choice((14, 30, 45, 60))) if chance.random() > 0.15 else None
    purchase_order = f"PO-{chance.randrange(10000, 99999)}" if chance.random() > 0.45 else None
    prefix = chance.choice(("INV-", "INV", "", "A-"))
    return {
        "vendor": chance.choice(VENDORS),
        "invoice_number": f"{prefix}{chance.randrange(1000, 99999)}",
        "total": total,
        "currency": currency,
        "due_date": due.isoformat() if due else None,
        "purchase_order": purchase_order,
        "symbol": symbol,
        "total_text": money(total, chance.random() > 0.5),
    }


FIELDS = ("vendor", "invoice_number", "total", "currency", "due_date", "purchase_order")


def invoices(rows: int) -> list[dict[str, Any]]:
    chance = random.Random(SEED)
    found = []
    for _ in range(rows):
        invoice = invoice_of(chance)
        text = chance.choice(WRITERS)(invoice, chance)
        found.append({"text": text, "fields": {name: invoice[name] for name in FIELDS}})
    return found


DRAFTS = 240
SHOP = "Brightwater Books"
CUSTOMERS = (
    "Amira",
    "Bastian",
    "Chiara",
    "Dmitri",
    "Elif",
    "Femi",
    "Greta",
    "Hamza",
    "Isla",
    "Joaquin",
    "Keiko",
    "Lorcan",
    "Maren",
    "Nikhil",
    "Odile",
    "Priya",
)
ITEMS = (
    "the hardback atlas",
    "the boxed poetry set",
    "the cookbook bundle",
    "the children's encyclopedia",
    "the travel journal",
    "the reading lamp",
    "the oak bookends",
    "the illustrated field guide",
)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday")
SIGN_OFF = f"Kind regards,\nThe {SHOP} team"

Case = dict[str, Any]
Scenario = Callable[[Case], tuple[str, str]]


def late(case: Case) -> tuple[str, str]:
    draft = (
        f"hi {case['name'].lower()} - order {case['order']} ({case['item']}) is late, courier lost it i think. "
        f"sending a new one {case['day']}, no charge. tracking by email"
    )
    reply = (
        f"Hello {case['name']},\n\nI'm sorry that order {case['order']}, {case['item']}, has not arrived. Our "
        f"courier appears to have lost it, so we are sending a replacement on {case['day']} at no charge. You will "
        f"receive the tracking number by email.\n\n{SIGN_OFF}"
    )
    return draft, reply


def refund(case: Case) -> tuple[str, str]:
    draft = (
        f"{case['name'].lower()}, refunded {case['amount']} for {case['order']}, takes {case['days']} days to show "
        "on card. sorry again"
    )
    reply = (
        f"Hello {case['name']},\n\nWe have refunded £{case['amount']} for order {case['order']}. It can take up "
        f"to {case['days']} working days to appear on your card. I'm sorry again for the trouble.\n\n{SIGN_OFF}"
    )
    return draft, reply


def wrong_item(case: Case) -> tuple[str, str]:
    draft = (
        f"hey {case['name'].lower()} we sent the wrong thing on {case['order']}, you should have got "
        f"{case['item']}. return label attached, right one goes out {case['day']}"
    )
    reply = (
        f"Hello {case['name']},\n\nI'm sorry we sent the wrong item on order {case['order']}; you should have "
        f"received {case['item']}. A prepaid return label is attached, and the right item leaves us on "
        f"{case['day']}.\n\n{SIGN_OFF}"
    )
    return draft, reply


def address(case: Case) -> tuple[str, str]:
    draft = (
        f"done - changed delivery address on {case['order']} to the new one. ships {case['day']}. thx {case['name']}"
    )
    reply = (
        f"Hello {case['name']},\n\nThank you for letting us know. We have changed the delivery address on order "
        f"{case['order']} to your new one, and it ships on {case['day']}.\n\n{SIGN_OFF}"
    )
    return draft, reply


def stock(case: Case) -> tuple[str, str]:
    draft = (
        f"{case['item']} out of stock sorry, back around {case['day']}. can cancel {case['order']} if u want, "
        "just reply"
    )
    reply = (
        f"Hello {case['name']},\n\nI'm sorry, {case['item']} is out of stock. We expect it back around "
        f"{case['day']}. If you would rather not wait, reply to this email and we will cancel order "
        f"{case['order']}.\n\n{SIGN_OFF}"
    )
    return draft, reply


def damaged(case: Case) -> tuple[str, str]:
    draft = (
        f"sorry {case['item']} came damaged ({case['order']}). pls send a photo and we'll replace or refund, "
        "whichever u prefer"
    )
    reply = (
        f"Hello {case['name']},\n\nI'm sorry {case['item']} arrived damaged on order {case['order']}. Please "
        f"send us a photo of it, and we will replace it or refund you, whichever you prefer.\n\n{SIGN_OFF}"
    )
    return draft, reply


SCENARIOS: tuple[Scenario, ...] = (late, refund, wrong_item, address, stock, damaged)


def drafts(rows: int) -> list[dict[str, Any]]:
    chance = random.Random(SEED)
    found = []
    for _ in range(rows):
        case = {
            "name": chance.choice(CUSTOMERS),
            "order": f"BW-{chance.randrange(10000, 99999)}",
            "item": chance.choice(ITEMS),
            "day": chance.choice(DAYS),
            "amount": f"{chance.uniform(6, 140):.2f}",
            "days": chance.choice((3, 5, 7)),
        }
        draft, reply = chance.choice(SCENARIOS)(case)
        found.append({"draft": draft, "reply": reply})
    return found


def write_jsonl(path: Path, rows: list[dict[str, Any]]) -> None:
    path.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows))


def main() -> None:
    write_jsonl(OUT / "demo_invoice_fields.jsonl", invoices(INVOICES))
    write_jsonl(OUT / "demo_reply_drafts.jsonl", drafts(DRAFTS))
    print(f"invoice_fields={INVOICES} reply_drafts={DRAFTS}")


if __name__ == "__main__":
    main()
