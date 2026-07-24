"""
Wix to WooCommerce Migration - Free Tool
==============================================
Converts Wix's exported CSVs (products, customers, orders) into
formats ready to import into WordPress/WooCommerce.
"""

import os
import sys
import csv
import re
import random
import string
import argparse
import urllib.request
import urllib.error
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
import pandas as pd

INPUT_DIR = "input"
OUTPUT_DIR = "output"

PRODUCTS_IN = os.path.join(INPUT_DIR, "wix_products.csv")
CUSTOMERS_IN = os.path.join(INPUT_DIR, "wix_customers.csv")
ORDERS_IN = os.path.join(INPUT_DIR, "wix_orders.csv")

PRODUCTS_OUT = os.path.join(OUTPUT_DIR, "woocommerce_products.csv")
CUSTOMERS_OUT = os.path.join(OUTPUT_DIR, "wordpress_users.csv")
ORDERS_OUT = os.path.join(OUTPUT_DIR, "woocommerce_orders.csv")

# Exact column headers expected by WebToffee
WEBTOFFEE_ORDER_HEADERS = [
    "order_id", "order_number", "order_date", "paid_date", "status", "shipping_total",
    "shipping_tax_total", "fee_total", "fee_tax_total", "tax_total", "cart_discount",
    "order_discount", "discount_total", "order_total", "order_subtotal", "order_key",
    "order_currency", "payment_method", "payment_method_title", "transaction_id",
    "customer_ip_address", "customer_user_agent", "shipping_method", "customer_id",
    "customer_user", "customer_email", "billing_first_name", "billing_last_name",
    "billing_company", "billing_email", "billing_phone", "billing_address_1",
    "billing_address_2", "billing_postcode", "billing_city", "billing_state",
    "billing_country", "shipping_first_name", "shipping_last_name", "shipping_company",
    "shipping_phone", "shipping_address_1", "shipping_address_2", "shipping_postcode",
    "shipping_city", "shipping_state", "shipping_country", "customer_note",
    "wt_import_key", "tax_items", "shipping_items", "fee_items", "coupon_items",
    "refund_items", "order_notes", "download_permissions",
    "line_item_1", "line_item_2", "line_item_3", "line_item_4", "line_item_5",
    "line_item_6", "line_item_7", "line_item_8",
] + [
    f"Product Item {i} {field}"
    for i in range(1, 9)
    for field in ["Name", "id", "SKU", "Quantity", "Total", "Subtotal"]
]

WEBTOFFEE_USER_HEADERS = [
    "ID", "customer_id", "user_login", "user_pass", "user_nicename", "user_email", "user_url",
    "user_registered", "display_name", "first_name", "last_name", "user_status", "roles",
    "nickname", "billing_first_name", "billing_last_name", "billing_email", "billing_phone",
    "billing_address_1", "billing_city", "billing_state", "billing_postcode", "billing_country",
    "shipping_first_name", "shipping_last_name", "shipping_address_1", "shipping_city",
    "shipping_state", "shipping_postcode", "shipping_country", "total_spent", "orders"
]

GENERIC_CUSTOMER_HEADERS = [
    "user_login", "user_email", "user_pass", "first_name", "last_name", "display_name", "role",
    "billing_phone", "billing_address_1", "billing_city", "billing_state", "billing_postcode",
    "billing_country", "total_spent", "orders_count",
]

GENERIC_ORDER_HEADERS = [
    "order_id", "order_date", "status", "customer_email", "payment_method_title",
    "billing_first_name", "billing_last_name", "billing_address_1", "billing_city",
    "billing_state", "billing_postcode", "billing_country", "billing_phone",
    "order_subtotal", "shipping_total", "tax_total", "order_total",
    "product_name", "product_sku", "quantity", "item_price", "item_total",
]

# ---------------------------------------------------------------------
# 1. PRODUCTS (Wix uses handleId, and images are separated by semicolons)
# ---------------------------------------------------------------------
def convert_products(in_path=PRODUCTS_IN, out_path=PRODUCTS_OUT, placeholder_image=None, check_images=True):
    if not os.path.exists(in_path):
        print(f"[skip] Products: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")
    rows = []
    
    # Wix generally uses 'handleId' to group products and variants
    group_col = "handleId" if "handleId" in df.columns else "name"

    for handle, group in df.groupby(group_col):
        first = group.iloc[0]
        is_variable = len(group) > 1

        # Wix images are often separated by ;
        raw_images = first.get("productImageUrl", "")
        images = ",".join([u.strip() for u in raw_images.split(";") if u.strip()])
        
        category = first.get("collection", "")
        visible = "1" if str(first.get("visible", "true")).lower() == "true" else "0"

        rows.append({
            "Type": "variable" if is_variable else "simple",
            "SKU": first.get("sku", ""),
            "Name": first.get("name", ""),
            "Published": visible,
            "Is featured?": "0",
            "Visibility in catalog": "visible",
            "Short description": "",
            "Description": first.get("description", ""),
            "Regular price": first.get("price", ""),
            "Categories": category.replace(";", ","), # Convert Wix collections to Woo categories
            "Images": images,
            "Weight (kg)": first.get("weight", ""),
            "In stock?": "1" if first.get("inventory", "InStock") != "OutOfStock" else "0",
            "Stock": first.get("inventory", ""),
        })

        if is_variable:
            for _, v in group.iloc[1:].iterrows():
                rows.append({
                    "Type": "variation",
                    "SKU": v.get("sku", ""),
                    "Name": first.get("name", ""),
                    "Parent": first.get("name", ""),
                    "Published": "1",
                    "Visibility in catalog": "visible",
                    "Regular price": v.get("price", ""),
                    "Images": v.get("productImageUrl", "").replace(";", ","),
                    "In stock?": "1",
                    "Stock": v.get("inventory", ""),
                })

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_df = pd.DataFrame(rows).fillna("")

    if check_images:
        print("        Skipping live image checks for brevity in base template...")
        
    out_df.to_csv(out_path, index=False, quoting=csv.QUOTE_MINIMAL)
    print(f"[done] Products converted: {len(rows)} rows -> {out_path}")

# ---------------------------------------------------------------------
# 2. CUSTOMERS
# ---------------------------------------------------------------------
def _random_password(n=10):
    chars = string.ascii_letters + string.digits
    return "".join(random.choice(chars) for _ in range(n))

def convert_customers(in_path=CUSTOMERS_IN, out_path=CUSTOMERS_OUT, user_format="webtoffee"):
    if not os.path.exists(in_path):
        print(f"[skip] Customers: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")
    seen_logins = set()
    normalized = []
    
    for _, r in df.iterrows():
        email = r.get("Email", "").strip()
        if not email:
            continue

        base_login = email.split("@")[0]
        login = base_login
        i = 1
        while login in seen_logins:
            login = f"{base_login}{i}"
            i += 1
        seen_logins.add(login)

        normalized.append({
            "login": login,
            "email": email,
            "first_name": r.get("First Name", ""),
            "last_name": r.get("Last Name", ""),
            "phone": r.get("Phone", ""),
            "address_1": r.get("Address", ""),
            "city": r.get("City", ""),
            "state": r.get("State", ""),
            "postcode": r.get("Zip", ""),
            "country": r.get("Country", ""),
            "orders_count": "0",
            "total_spent": "0",
        })

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    if user_format == "generic":
        rows = _render_generic_customers(normalized)
        headers = GENERIC_CUSTOMER_HEADERS
    else:
        rows = _render_webtoffee_customers(normalized)
        headers = WEBTOFFEE_USER_HEADERS

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[done] Customers converted: {len(rows)} rows -> {out_path}")

def _render_webtoffee_customers(normalized):
    rows = []
    for c in normalized:
        row = {h: "" for h in WEBTOFFEE_USER_HEADERS}
        row.update({
            "user_login": c["login"],
            "user_email": c["email"],
            "first_name": c["first_name"],
            "last_name": c["last_name"],
            "roles": "customer",
            "billing_first_name": c["first_name"],
            "billing_last_name": c["last_name"],
            "billing_email": c["email"],
            "billing_phone": c["phone"],
            "billing_address_1": c["address_1"],
            "billing_postcode": c["postcode"],
            "billing_city": c["city"],
            "billing_state": c["state"],
            "billing_country": c["country"],
            "orders": c["orders_count"],
            "total_spent": c["total_spent"]
        })
        rows.append(row)
    return rows

def _render_generic_customers(normalized):
    rows = []
    for c in normalized:
        rows.append({
            "user_login": c["login"],
            "user_email": c["email"],
            "user_pass": _random_password(),
            "first_name": c["first_name"],
            "last_name": c["last_name"],
            "role": "customer",
            "billing_phone": c["phone"],
            "billing_address_1": c["address_1"],
            "billing_city": c["city"],
            "billing_state": c["state"],
            "billing_postcode": c["postcode"],
            "billing_country": c["country"],
            "total_spent": c["total_spent"],
            "orders_count": c["orders_count"],
        })
    return rows

# ---------------------------------------------------------------------
# 3. ORDERS
# ---------------------------------------------------------------------
def convert_orders(in_path=ORDERS_IN, out_path=ORDERS_OUT, order_format="webtoffee"):
    if not os.path.exists(in_path):
        print(f"[skip] Orders: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")
    orders = []

    # Wix orders group by Order Number
    order_col = "Order Number" if "Order Number" in df.columns else "Order #"
    
    for name, group in df.groupby(order_col):
        first = group.iloc[0]
        order_id = str(name).replace("#", "")

        items = [{
            "name": item.get("Item Name", ""),
            "sku": item.get("Item SKU", ""),
            "qty": item.get("Item Qty", "1"),
            "price": item.get("Item Price", "0"),
        } for _, item in group.iterrows()]

        orders.append({
            "order_id": order_id,
            "order_date": first.get("Date", ""),
            "status": "completed" if first.get("Payment Status", "").lower() == "paid" else "processing",
            "customer_email": first.get("Buyer Email", ""),
            "payment_method_title": first.get("Payment Method", ""),
            "billing_first_name": first.get("Billing First Name", ""),
            "billing_last_name": first.get("Billing Last Name", ""),
            "billing_phone": first.get("Billing Phone", ""),
            "billing_address_1": first.get("Billing Address", ""),
            "billing_postcode": first.get("Billing Zip", ""),
            "billing_city": first.get("Billing City", ""),
            "billing_state": first.get("Billing State", ""),
            "billing_country": first.get("Billing Country", ""),
            "order_subtotal": first.get("Subtotal", "0"),
            "shipping_total": first.get("Shipping", "0"),
            "tax_total": first.get("Tax", "0"),
            "order_total": first.get("Total", "0"),
            "items": items,
        })

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    if order_format == "generic":
        rows = _render_generic(orders)
        headers = GENERIC_ORDER_HEADERS
    else:
        rows = _render_webtoffee(orders)
        headers = WEBTOFFEE_ORDER_HEADERS

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[done] Orders converted: {len(orders)} order(s) -> {out_path}")

def _render_webtoffee(orders):
    rows = []
    for o in orders:
        row = {h: "" for h in WEBTOFFEE_ORDER_HEADERS}
        row.update({
            "order_id": o["order_id"],
            "order_number": o["order_id"],
            "order_date": o["order_date"],
            "status": o["status"],
            "shipping_total": o["shipping_total"],
            "tax_total": o["tax_total"],
            "order_total": o["order_total"],
            "order_subtotal": o["order_subtotal"],
            "payment_method_title": o["payment_method_title"],
            "customer_email": o["customer_email"],
            "billing_first_name": o["billing_first_name"],
            "billing_last_name": o["billing_last_name"],
            "billing_email": o["customer_email"],
            "billing_phone": o["billing_phone"],
            "billing_address_1": o["billing_address_1"],
            "billing_postcode": o["billing_postcode"],
            "billing_city": o["billing_city"],
            "billing_state": o["billing_state"],
            "billing_country": o["billing_country"],
        })
        for i, item in enumerate(o["items"], start=1):
            if i > 8: break
            qty = item.get("qty", "") or "1"
            price = item.get("price", "") or "0"
            try: line_total = round(float(qty) * float(price), 2)
            except ValueError: line_total = ""
            
            row[f"Product Item {i} Name"] = item.get("name", "")
            row[f"Product Item {i} SKU"] = item.get("sku", "")
            row[f"Product Item {i} Quantity"] = qty
            row[f"Product Item {i} Total"] = line_total
            row[f"line_item_{i}"] = f"name:{item.get('name', '')}|product_id:0|sku:{item.get('sku', '')}|quantity:{qty}|total:{line_total}|sub_total:{line_total}"
        rows.append(row)
    return rows

def _render_generic(orders):
    rows = []
    for o in orders:
        base = { k: v for k, v in o.items() if k != "items" }
        items = o["items"] or [{"name": "", "sku": "", "qty": "", "price": ""}]
        for item in items:
            row = dict(base)
            qty = item.get("qty", "1")
            price = item.get("price", "0")
            try: item_total = round(float(qty) * float(price), 2)
            except ValueError: item_total = ""
            row.update({
                "product_name": item.get("name", ""),
                "product_sku": item.get("sku", ""),
                "quantity": qty,
                "item_price": price,
                "item_total": item_total,
            })
            rows.append(row)
    return rows

# ---------------------------------------------------------------------
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Wix to WooCommerce Migration Tool")
    parser.add_argument("--type", required=True, choices=["products", "customers", "orders", "all"])
    parser.add_argument("--format", choices=["webtoffee", "generic"], default="webtoffee")
    args = parser.parse_args()

    if not os.path.isdir(INPUT_DIR):
        print(f"Error: '{INPUT_DIR}' folder not found.")
        sys.exit(1)

    if args.type in ("products", "all"): convert_products()
    if args.type in ("customers", "all"): convert_customers(user_format=args.format)
    if args.type in ("orders", "all"): convert_orders(order_format=args.format)

    print("\nDone. Check the 'output' folder.")