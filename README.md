# Shop inventory and orders

    pip install -r requirements.txt
    streamlit run app.py
    pytest

Data is saved in `shop.db` (SQLite). Back that file up.

## How it works
- Add products, then set opening stock with "Adjust stock".
- Orders start as pending. Stock only changes when you complete them.
- Low stock shows in the sidebar. `python notify.py` emails it; set SMTP_HOST,
  SMTP_USER, SMTP_PASSWORD and ALERT_TO (without SMTP_HOST it just prints).

## Data model
orders -> order_items <- products -> stock_movements. `low_stock` is a view.

## Not included yet
Logins, VAT, returns, part deliveries. Don't put it on the internet without a login.
