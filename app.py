"""Shop screens. Run with: streamlit run app.py"""
from datetime import date, timedelta

import pandas as pd
import streamlit as st

import inventory as inv

st.set_page_config(page_title="Shop stock", layout="wide")
db = inv.connect()


def run(action, message):
    """Run a change, then refresh, or show why it failed."""
    try:
        action()
    except ValueError as error:
        st.error(str(error))
    else:
        st.session_state.flash = message
        st.session_state.version = st.session_state.get("version", 0) + 1
        st.rerun()


def cents(amount):
    return round(amount * 100)


def table(rows, empty):
    if rows:
        st.dataframe(rows, hide_index=True)
    else:
        st.info(empty)


if "flash" in st.session_state:
    st.toast(st.session_state.pop("flash"))

page = st.sidebar.radio("Go to", ["Stock", "Orders", "Reports"])
low = inv.query(db, "SELECT * FROM low_stock ORDER BY stock")
if low:
    st.sidebar.warning(f"{len(low)} product(s) low on stock")
    for item in low:
        st.sidebar.write(f"{item['name']}: {item['stock']} left")

products = inv.query(db, "SELECT * FROM products ORDER BY name")
labels = {f"{p['name']} ({p['sku']})": p for p in products}
version = st.session_state.get("version", 0)  # new widget keys clear the forms

if page == "Stock":
    st.title("Stock")
    table(
        [{"SKU": p["sku"], "Product": p["name"], "In stock": p["stock"],
          "Reorder at": p["reorder_level"], "Cost": p["cost_cents"] / 100,
          "Price": p["price_cents"] / 100} for p in products],
        "No products yet. Add your first one below.",
    )

    with st.expander("Add a product", expanded=not products):
        with st.form(f"add{version}"):
            sku = st.text_input("SKU")
            name = st.text_input("Name")
            cost = st.number_input("Cost price (R)", min_value=0.0)
            price = st.number_input("Selling price (R)", min_value=0.0)
            level = st.number_input("Reorder at", min_value=0, value=5)
            if st.form_submit_button("Add product"):
                run(lambda: inv.add_product(db, sku, name, cents(cost), cents(price), level),
                    "Product added")

    if products:
        with st.expander("Edit prices or correct stock"):
            p = labels[st.selectbox("Product", labels)]
            key = f"{p['id']}-{version}"
            cost = st.number_input("Cost (R)", 0.0, value=p["cost_cents"] / 100, key="c" + key)
            price = st.number_input("Price (R)", 0.0, value=p["price_cents"] / 100, key="p" + key)
            level = st.number_input("Reorder level", 0, value=p["reorder_level"], key="l" + key)
            if st.button("Save changes"):
                run(lambda: inv.update_product(db, p["id"], cents(cost), cents(price), level),
                    "Changes saved")
            change = st.number_input("Add or remove units", value=0, step=1, key="q" + key)
            reason = st.text_input("Reason", placeholder="Opening stock, damaged...", key="r" + key)
            if st.button("Adjust stock"):
                run(lambda: inv.adjust_stock(db, p["id"], change, reason), "Stock adjusted")

elif page == "Orders":
    st.title("Orders")
    if not products:
        st.info("Add a product on the Stock page first.")
    else:
        kind = st.radio("Type", ["sale", "purchase"], horizontal=True, format_func=str.title)
        party = st.text_input("Customer" if kind == "sale" else "Supplier", key=f"party{version}")
        lines = st.data_editor(
            pd.DataFrame({"Product": pd.Series(dtype="str"), "Quantity": pd.Series(dtype="int")}),
            num_rows="dynamic", hide_index=True, key=f"lines{version}",
            column_config={
                "Product": st.column_config.SelectboxColumn(options=list(labels), required=True),
                "Quantity": st.column_config.NumberColumn(min_value=1, step=1, required=True),
            },
        )
        if st.button("Create order", type="primary"):
            items = [(labels[r.Product]["id"], int(r.Quantity), None)
                     for r in lines.dropna().itertuples()]
            run(lambda: inv.create_order(db, kind, party, items), "Order created")

    st.subheader("Order history")
    orders = inv.list_orders(db)
    table(orders, "No orders yet.")
    pending = {f"#{o['id']} {o['kind']}: {o['party']}": o["id"]
               for o in orders if o["status"] == "pending"}
    if pending:
        chosen = pending[st.selectbox("Pending order", pending)]
        left, right = st.columns(2)
        if left.button("Complete (goods have moved)"):
            run(lambda: inv.complete_order(db, chosen), "Order completed")
        if right.button("Cancel order"):
            run(lambda: inv.cancel_order(db, chosen), "Order cancelled")

else:
    st.title("Reports")
    start = st.date_input("From", date.today() - timedelta(days=30))
    end = st.date_input("To", date.today())
    sales = inv.sales_by_product(db, start, end)
    a, b, c = st.columns(3)
    a.metric("Revenue", f"R {sum(r['revenue'] for r in sales):,.2f}")
    b.metric("Gross profit", f"R {sum(r['profit'] for r in sales):,.2f}")
    c.metric("Stock value at cost",
             f"R {sum(p['stock'] * p['cost_cents'] for p in products) / 100:,.2f}")
    table(sales, "No completed sales in this period.")
    if sales:
        st.bar_chart(pd.DataFrame(sales), x="name", y="revenue")
        st.download_button("Download CSV", pd.DataFrame(sales).to_csv(index=False), "sales.csv")
    st.subheader("Recent stock movements")
    table(inv.query(db, """
        SELECT m.created_at, p.name, m.change, m.reason
        FROM stock_movements m JOIN products p ON p.id = m.product_id
        ORDER BY m.id DESC LIMIT 50"""), "No stock movements yet.")
