"""Email the low stock list. Schedule it once a day (cron or Task Scheduler)."""
import os
import smtplib
from email.message import EmailMessage

import inventory as inv


def main():
    rows = inv.query(inv.connect(), "SELECT * FROM low_stock ORDER BY stock")
    if not rows:
        return
    body = "\n".join(
        f"{r['name']} ({r['sku']}): {r['stock']} left, reorder at {r['reorder_level']}"
        for r in rows
    )
    if not os.getenv("SMTP_HOST"):
        print(body)
        return
    msg = EmailMessage()
    msg["Subject"] = f"Low stock: {len(rows)} product(s)"
    msg["From"] = os.environ["SMTP_USER"]
    msg["To"] = os.environ["ALERT_TO"]
    msg.set_content(body)
    with smtplib.SMTP(os.environ["SMTP_HOST"], 587, timeout=30) as smtp:
        smtp.starttls()
        smtp.login(os.environ["SMTP_USER"], os.environ["SMTP_PASSWORD"])
        smtp.send_message(msg)


if __name__ == "__main__":
    main()
