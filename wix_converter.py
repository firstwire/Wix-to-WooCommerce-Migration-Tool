"""
Wix to WooCommerce Migration - Free Tool
==========================================
Converts Wix's exported CSVs (products, contacts, orders) into formats
ready to import into WordPress/WooCommerce.

Folder structure expected:

    Wix_to_WooCommerce_migration/
        wix_converter.py
        input/
            wix_products.csv
            wix_contacts.csv
            wix_orders.csv

Usage:
    python wix_converter.py --type products    (convert only products)
    python wix_converter.py --type customers   (convert only contacts/customers)
    python wix_converter.py --type orders      (convert only orders)
    python wix_converter.py --type all         (convert everything found in input/)

Where to get each Wix export:
    Products : Store Products > More Actions > Export             -> wix_products.csv
    Contacts : Contacts        > More Actions > Export Contacts    -> wix_contacts.csv
    Orders   : Orders          > select orders > More Actions > Export -> wix_orders.csv

Note on Contacts / Orders column names:
    Wix's Products export has a fixed, documented column layout, so that
    parser matches Wix's exact column names.
    Wix's Contacts and Orders exports let YOU choose which columns to
    include, and the exact header text can differ slightly between sites
    (e.g. "Postal Code" vs "Zip", "Phone" vs "Phone 1"). To handle this,
    the Contacts/Orders parsers look for several likely header spellings
    for each field automatically. After running, check the printed
    "column mapping" summary (and output/column_mapping_report.txt) to
    confirm nothing important was missed - if a field shows up empty,
    open your Wix CSV and see what that column is actually called, then
    rename it to match one of the candidates listed in this file (search
    for "CANDIDATES" below) or just tell me the exact header and I'll add it.

Image checking (products only):
    Every image URL is checked live before writing the output file.
    - If it returns HTTP 200, the URL is kept.
    - If it fails (404, timeout, dead server, etc.), it is skipped for
      that product. Optionally, a placeholder image can be used instead:

        python wix_converter.py --type products --placeholder-image https://example.com/no-image.jpg

    A separate output/missing_images_report.csv lists every product whose
    image(s) failed the check, so you know what to fix manually later.

Output files are written to the "output" folder:
    output/woocommerce_products.csv
    output/wordpress_users.csv
    output/woocommerce_orders.csv
    output/missing_images_report.csv     (only if any image URL failed)
    output/column_mapping_report.txt     (only for customers/orders)

Requires: pandas   (pip install pandas)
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
CUSTOMERS_IN = os.path.join(INPUT_DIR, "wix_contacts.csv")
ORDERS_IN = os.path.join(INPUT_DIR, "wix_orders.csv")

PRODUCTS_OUT = os.path.join(OUTPUT_DIR, "woocommerce_products.csv")
CUSTOMERS_OUT = os.path.join(OUTPUT_DIR, "wordpress_users.csv")
ORDERS_OUT = os.path.join(OUTPUT_DIR, "woocommerce_orders.csv")

# Exact column headers expected by the WebToffee "Order & Customer CSV
# Import/Export for WooCommerce" plugin's order importer. Supports up to
# 8 line items per order via the repeated "Product Item N ..." columns.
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
    "meta:_wc_order_attribution_device_type", "meta:_wc_order_attribution_referrer",
    "meta:_wc_order_attribution_session_count", "meta:_wc_order_attribution_session_entry",
    "meta:_wc_order_attribution_session_pages", "meta:_wc_order_attribution_session_start_time",
    "meta:_wc_order_attribution_source_type", "meta:_wc_order_attribution_user_agent",
    "meta:_wc_order_attribution_utm_source", "meta:_wc_shipment_tracking_items",
    "line_item_1", "line_item_2", "line_item_3", "line_item_4", "line_item_5",
    "line_item_6", "line_item_7", "line_item_8",
] + [
    f"Product Item {i} {field}"
    for i in range(1, 9)
    for field in ["Name", "id", "SKU", "Quantity", "Total", "Subtotal"]
]

GENERIC_ORDER_HEADERS = [
    "order_id", "order_date", "paid_date", "status", "currency",
    "customer_email", "payment_method_title",
    "billing_first_name", "billing_last_name", "billing_address_1", "billing_address_2",
    "billing_city", "billing_state", "billing_postcode", "billing_country", "billing_phone",
    "shipping_first_name", "shipping_last_name", "shipping_address_1", "shipping_address_2",
    "shipping_city", "shipping_state", "shipping_postcode", "shipping_country",
    "order_subtotal", "shipping_total", "tax_total", "discount_total", "order_total",
    "coupon_code",
    "product_name", "product_sku", "quantity", "item_price", "item_total",
]

WEBTOFFEE_USER_HEADERS = [
    "ID", "customer_id", "user_login", "user_pass", "user_nicename", "user_email", "user_url",
    "user_registered", "display_name", "first_name", "last_name", "user_status", "roles",
    "nickname", "description", "rich_editing", "syntax_highlighting", "admin_color", "use_ssl",
    "show_admin_bar_front", "locale", "NStSx_user_level", "dismissed_wp_pointers",
    "show_welcome_panel", "session_tokens", "last_update", "is_geuest_user", "orders",
    "billing_first_name", "billing_last_name", "billing_company", "billing_email", "billing_phone",
    "billing_address_1", "billing_address_2", "billing_postcode", "billing_city", "billing_state",
    "billing_country", "shipping_first_name", "shipping_last_name", "shipping_company",
    "shipping_phone", "shipping_address_1", "shipping_address_2", "shipping_postcode",
    "shipping_city", "shipping_state", "shipping_country", "wc_last_active", "total_spent", "aov",
]

GENERIC_CUSTOMER_HEADERS = [
    "user_login", "user_email", "user_pass", "first_name", "last_name", "display_name", "role",
    "billing_first_name", "billing_last_name", "billing_company", "billing_email", "billing_phone",
    "billing_address_1", "billing_address_2", "billing_city", "billing_state", "billing_postcode",
    "billing_country", "total_spent", "orders_count",
]


def _first(row, candidates, default=""):
    """Return the first non-blank value found in `row` for any of the
    candidate column names (case-insensitive, whitespace-tolerant)."""
    lookup = {str(k).strip().lower(): k for k in row.index}
    for cand in candidates:
        key = lookup.get(cand.strip().lower())
        if key is not None:
            val = row[key]
            if pd.notna(val) and str(val).strip() != "":
                return str(val).strip()
    return default


def _find_column(df, candidates):
    """Return the actual column name in df matching one of the candidates
    (case-insensitive), or None if none of them exist."""
    lookup = {str(c).strip().lower(): c for c in df.columns}
    for cand in candidates:
        key = lookup.get(cand.strip().lower())
        if key is not None:
            return key
    return None


# ---------------------------------------------------------------------
# 1. PRODUCTS  ->  WooCommerce Product CSV Importer format
#    (WooCommerce > Products > Import)
#
#    Wix's product export is a fixed, documented layout:
#    handleId, fieldType, name, description, productImageUrl, collection,
#    sku, ribbon, price, surcharge, visible, discountMode, discountValue,
#    inventory, weight, cost, productOptionName1..6, productOptionType1..6,
#    productOptionDescription1..6, customTextField1,
#    customTextFieldDescription1, customTextFieldMandatory1,
#    additionalInfoTitle1..6, additionalInfoDescription1..6, brand
#
#    fieldType is "Product" (the parent row), "Variant" (one row per
#    variant, sharing the same handleId), or "Media" (extra image/video
#    rows, also sharing the same handleId).
# ---------------------------------------------------------------------
def convert_products(in_path=PRODUCTS_IN, out_path=PRODUCTS_OUT, placeholder_image=None, check_images=True):
    if not os.path.exists(in_path):
        print(f"[skip] Products: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")
    if "handleId" not in df.columns or "fieldType" not in df.columns:
        print(f"[error] '{in_path}' doesn't look like a Wix products export "
              f"(missing 'handleId'/'fieldType' columns). Re-export from "
              f"Store Products > More Actions > Export.")
        return

    option_name_cols = [c for c in df.columns if re.match(r"^productOptionName\d+$", c)]
    option_desc_cols = [c for c in df.columns if re.match(r"^productOptionDescription\d+$", c)]

    rows = []
    for handle, group in df.groupby("handleId", sort=False):
        product_rows = group[group["fieldType"].str.lower() == "product"]
        variant_rows = group[group["fieldType"].str.lower() == "variant"]
        media_rows = group[group["fieldType"].str.lower() == "media"]

        if product_rows.empty:
            # Malformed group (no parent row) - skip but warn.
            print(f"        Warning: handleId '{handle}' has no 'Product' row - skipped.")
            continue
        first = product_rows.iloc[0]

        is_variable = not variant_rows.empty

        images = []
        for _, r in group.iterrows():
            img = r.get("productImageUrl", "")
            if img:
                images.extend([u.strip() for u in str(img).split(";") if u.strip()])
        images = list(dict.fromkeys(images))  # de-dupe, keep order

        price, sale_price = _wix_price_and_sale(first)

        rows.append({
            "Type": "variable" if is_variable else "simple",
            "SKU": first.get("sku", ""),
            "Name": first.get("name", ""),
            "Published": "1" if str(first.get("visible", "TRUE")).strip().upper() != "FALSE" else "0",
            "Is featured?": "0",
            "Visibility in catalog": "visible",
            "Short description": "",
            "Description": first.get("description", ""),
            "Regular price": price,
            "Sale price": sale_price,
            "Categories": first.get("collection", "").replace(";", ","),
            "Tags": first.get("ribbon", ""),
            "Images": ",".join(images),
            "Weight (kg)": first.get("weight", ""),
            "In stock?": "0" if str(first.get("inventory", "")).strip().lower() == "out_of_stock" else "1",
            "Stock": first.get("inventory", "") if str(first.get("inventory", "")).isdigit() else "",
        })

        if is_variable:
            for attr_i, name_col in enumerate(option_name_cols, start=1):
                attr_name = first.get(name_col, "")
                if attr_name:
                    rows[-1][f"Attribute {attr_i} name"] = attr_name
                    rows[-1][f"Attribute {attr_i} global"] = "0"

            for _, v in variant_rows.iterrows():
                v_price, v_sale = _wix_price_and_sale(v)
                variation_row = {
                    "Type": "variation",
                    "SKU": v.get("sku", ""),
                    "Name": first.get("name", ""),
                    "Parent": first.get("name", ""),
                    "Published": "1",
                    "Is featured?": "0",
                    "Visibility in catalog": "visible",
                    "Regular price": v_price,
                    "Sale price": v_sale,
                    "Images": v.get("productImageUrl", "").split(";")[0] if v.get("productImageUrl", "") else "",
                    "In stock?": "0" if str(v.get("inventory", "")).strip().lower() == "out_of_stock" else "1",
                    "Stock": v.get("inventory", "") if str(v.get("inventory", "")).isdigit() else "",
                }
                for attr_i, (name_col, desc_col) in enumerate(zip(option_name_cols, option_desc_cols), start=1):
                    attr_val = v.get(desc_col, "")
                    if attr_val:
                        variation_row[f"Attribute {attr_i} name"] = v.get(name_col, "") or first.get(name_col, "")
                        variation_row[f"Attribute {attr_i} value(s)"] = attr_val
                rows.append(variation_row)

    if not rows:
        print(f"[skip] Products: no valid product rows found in '{in_path}'.")
        return

    os.makedirs(OUTPUT_DIR, exist_ok=True)
    out_df = pd.DataFrame(rows).fillna("")
    out_df["Visibility in catalog"] = out_df["Visibility in catalog"].replace("", "visible")

    missing_rows = []

    if check_images:
        all_urls = set()
        for images_str in out_df["Images"]:
            if images_str:
                all_urls.update(u.strip() for u in images_str.split(",") if u.strip())

        print(f"        Checking {len(all_urls)} unique image URL(s)... this may take a moment.")
        url_status = {}
        with ThreadPoolExecutor(max_workers=10) as executor:
            results = executor.map(_check_image_url, all_urls)
            for url, ok in zip(all_urls, results):
                url_status[url] = ok

        working = sum(1 for ok in url_status.values() if ok)
        print(f"        Image check done: {working}/{len(all_urls)} URL(s) returned OK (HTTP 200).")

        def _filter_images(images_str, name, sku):
            if not images_str:
                return images_str
            urls = [u.strip() for u in images_str.split(",") if u.strip()]
            good = [u for u in urls if url_status.get(u)]
            bad = [u for u in urls if not url_status.get(u)]
            if bad:
                missing_rows.append({
                    "Name": name,
                    "SKU": sku,
                    "Failed Image URL(s)": ", ".join(bad),
                })
            if good:
                return ",".join(good)
            if placeholder_image:
                return placeholder_image
            return ""

        out_df["Images"] = [
            _filter_images(img, name, sku)
            for img, name, sku in zip(out_df["Images"], out_df["Name"], out_df["SKU"])
        ]

    out_df.to_csv(out_path, index=False, quoting=csv.QUOTE_MINIMAL)
    print(f"[done] Products converted: {len(rows)} rows -> {out_path}")

    if missing_rows:
        report_path = os.path.join(OUTPUT_DIR, "missing_images_report.csv")
        pd.DataFrame(missing_rows).to_csv(report_path, index=False, quoting=csv.QUOTE_MINIMAL)
        action = f"replaced with the placeholder image ({placeholder_image})" if placeholder_image else "left blank (skipped)"
        print(f"        Warning: {len(missing_rows)} row(s) had one or more image URLs that failed the "
              f"live check - those images were {action}. See {report_path} for the full list.")


def _wix_price_and_sale(row):
    """Wix stores the normal price in 'price' and, if a discount is active,
    'discountMode' ('PERCENT' or 'AMOUNT') + 'discountValue'. WooCommerce's
    importer wants Regular price = original price, Sale price = discounted
    price - so we compute the sale price here rather than copying a
    "compare at" style field (Wix doesn't have one)."""
    price_raw = row.get("price", "")
    try:
        price = float(price_raw)
    except (ValueError, TypeError):
        return price_raw, ""

    mode = str(row.get("discountMode", "")).strip().upper()
    value_raw = row.get("discountValue", "")
    try:
        value = float(value_raw)
    except (ValueError, TypeError):
        value = 0

    if mode == "PERCENT" and value:
        sale = round(price * (1 - value / 100), 2)
        return price_raw, sale
    if mode in ("AMOUNT", "FLAT") and value:
        sale = round(price - value, 2)
        return price_raw, sale
    return price_raw, ""


def _check_image_url(url, timeout=6):
    """Return True if the URL responds with HTTP 200 AND ends with a file
    extension WordPress recognizes as an image."""
    valid_extensions = (".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp")
    path = urllib.parse.urlparse(url).path.lower()
    if not path.endswith(valid_extensions):
        return False

    try:
        req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            if resp.status == 200:
                return True
    except Exception:
        pass
    try:
        req = urllib.request.Request(url, method="GET", headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status == 200
    except Exception:
        return False


# ---------------------------------------------------------------------
# 2. CONTACTS  ->  WordPress Users CSV
#    (Needs a plugin such as "Import Users from CSV", or WebToffee's
#    Customer importer)
#
#    Wix lets you pick which contact columns to export, so header names
#    vary a bit between sites. CANDIDATES below cover the common
#    spellings; add more here if your export uses something different.
# ---------------------------------------------------------------------
CANDIDATES = {
    "email": ["Email", "Email 1", "Main Email", "Primary Email"],
    "first_name": ["First Name", "Name - First", "Given Name"],
    "last_name": ["Last Name", "Name - Last", "Family Name", "Surname"],
    "phone": ["Phone", "Phone 1", "Main Phone", "Primary Phone", "Mobile"],
    "company": ["Company", "Company Name", "Organization"],
    "address_1": ["Address Line", "Address Line 1", "Street Address", "Address"],
    "address_2": ["Address Line 2", "Apt/Unit#", "Apartment/Suite"],
    "city": ["City"],
    "state": ["Subdivision", "State", "Province", "State/Province"],
    "postcode": ["Postal Code", "Zip", "Zip Code", "Postcode"],
    "country": ["Country"],
}


def _random_password(n=10):
    chars = string.ascii_letters + string.digits
    return "".join(random.choice(chars) for _ in range(n))


def convert_customers(in_path=CUSTOMERS_IN, out_path=CUSTOMERS_OUT, user_format="webtoffee"):
    if not os.path.exists(in_path):
        print(f"[skip] Customers: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")

    mapping_report = []
    for field, cands in CANDIDATES.items():
        found = _find_column(df, cands)
        mapping_report.append(f"  {field:12s} -> {found if found else '(not found - left blank)'}")

    seen_logins = set()
    normalized = []
    skipped_no_email = 0
    for _, r in df.iterrows():
        email = _first(r, CANDIDATES["email"])
        if not email:
            skipped_no_email += 1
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
            "first_name": _first(r, CANDIDATES["first_name"]),
            "last_name": _first(r, CANDIDATES["last_name"]),
            "company": _first(r, CANDIDATES["company"]),
            "address_1": _first(r, CANDIDATES["address_1"]),
            "address_2": _first(r, CANDIDATES["address_2"]),
            "city": _first(r, CANDIDATES["city"]),
            "state": _first(r, CANDIDATES["state"]),
            "postcode": _first(r, CANDIDATES["postcode"]),
            "country": _first(r, CANDIDATES["country"]),
            "phone": _first(r, CANDIDATES["phone"]),
            "orders_count": "0",
            "total_spent": "0",
        })

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if user_format == "generic":
        rows = _render_generic_customers(normalized)
        headers = GENERIC_CUSTOMER_HEADERS
        note = ("Format: generic/universal. Import with a plugin like 'Import Users from CSV' or "
                "WP All Import - when mapping columns, make sure 'role' is mapped to Woo's Customer "
                "role (not left unmapped, or it will default to Subscriber).")
    else:
        rows = _render_webtoffee_customers(normalized)
        headers = WEBTOFFEE_USER_HEADERS
        note = ("Format: WebToffee 'Order & Customer CSV Import/Export for WooCommerce' - import "
                "this file using that plugin's Customer importer. The 'roles' column is set to "
                "'customer' for every row.")

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[done] Customers converted: {len(rows)} rows -> {out_path}")
    print(f"        {note}")
    print("        Note: user_pass is left blank/auto-generated - customers will need to reset password.")
    if skipped_no_email:
        print(f"        Skipped {skipped_no_email} contact(s) with no email address (WordPress users require one).")

    report_path = os.path.join(OUTPUT_DIR, "column_mapping_report.txt")
    with open(report_path, "a", encoding="utf-8") as f:
        f.write("Contacts column mapping (Wix column -> field):\n")
        f.write("\n".join(mapping_report) + "\n\n")
    print(f"        Column mapping used for this file was written to {report_path} - please check it.")


def _render_webtoffee_customers(normalized):
    rows = []
    for c in normalized:
        try:
            aov = round(float(c["total_spent"]) / float(c["orders_count"]), 2) if float(c["orders_count"]) > 0 else 0
        except ValueError:
            aov = 0
        row = {h: "" for h in WEBTOFFEE_USER_HEADERS}
        row.update({
            "user_login": c["login"],
            "user_nicename": re.sub(r"[^a-z0-9]+", "-", c["login"].lower()).strip("-"),
            "user_email": c["email"],
            "display_name": f"{c['first_name']} {c['last_name']}".strip() or c["login"],
            "first_name": c["first_name"],
            "last_name": c["last_name"],
            "user_status": "0",
            "roles": "customer",
            "nickname": c["login"],
            "is_geuest_user": "0",
            "orders": c["orders_count"],
            "billing_first_name": c["first_name"],
            "billing_last_name": c["last_name"],
            "billing_company": c["company"],
            "billing_email": c["email"],
            "billing_phone": c["phone"],
            "billing_address_1": c["address_1"],
            "billing_address_2": c["address_2"],
            "billing_postcode": c["postcode"],
            "billing_city": c["city"],
            "billing_state": c["state"],
            "billing_country": c["country"],
            "shipping_first_name": c["first_name"],
            "shipping_last_name": c["last_name"],
            "shipping_company": c["company"],
            "shipping_phone": c["phone"],
            "shipping_address_1": c["address_1"],
            "shipping_address_2": c["address_2"],
            "shipping_postcode": c["postcode"],
            "shipping_city": c["city"],
            "shipping_state": c["state"],
            "shipping_country": c["country"],
            "total_spent": c["total_spent"],
            "aov": aov,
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
            "display_name": f"{c['first_name']} {c['last_name']}".strip() or c["login"],
            "role": "customer",
            "billing_first_name": c["first_name"],
            "billing_last_name": c["last_name"],
            "billing_company": c["company"],
            "billing_email": c["email"],
            "billing_phone": c["phone"],
            "billing_address_1": c["address_1"],
            "billing_address_2": c["address_2"],
            "billing_city": c["city"],
            "billing_state": c["state"],
            "billing_postcode": c["postcode"],
            "billing_country": c["country"],
            "total_spent": c["total_spent"],
            "orders_count": c["orders_count"],
        })
    return rows


# ---------------------------------------------------------------------
# 3. ORDERS  ->  normalized parsing, then rendered into whichever
#    import-plugin format the user needs (--format webtoffee | generic)
#
#    Wix's order export is also column-customizable, and can be either
#    one row per order (with a single combined item description) or
#    one row per line item (grouped by an order number). This parser
#    handles both: it groups rows by whichever order-id-like column it
#    finds, and if an "item name" cell contains several items separated
#    by ';' or a newline, it splits them into separate line items.
# ---------------------------------------------------------------------
ORDER_CANDIDATES = {
    "order_id": ["Order Number", "Order #", "Order No", "Order ID", "Order number", "#"],
    "order_date": ["Order Date", "Date Created", "Created Date", "Date"],
    "status": ["Payment Status", "Order Status", "Fulfillment Status", "Status"],
    "currency": ["Currency"],
    "customer_email": ["Email", "Buyer Email", "Customer Email"],
    "first_name": ["Billing First Name", "First Name", "Recipient Name"],
    "last_name": ["Billing Last Name", "Last Name"],
    "phone": ["Phone", "Billing Phone", "Buyer Phone"],
    "billing_address_1": ["Billing Address", "Billing Address Line 1", "Billing Street Address"],
    "billing_city": ["Billing City"],
    "billing_state": ["Billing State", "Billing Province"],
    "billing_postcode": ["Billing Zip", "Billing Postal Code"],
    "billing_country": ["Billing Country"],
    "shipping_address_1": ["Shipping Address", "Shipping Address Line 1", "Shipping Street Address"],
    "shipping_city": ["Shipping City"],
    "shipping_state": ["Shipping State", "Shipping Province"],
    "shipping_postcode": ["Shipping Zip", "Shipping Postal Code"],
    "shipping_country": ["Shipping Country"],
    "payment_method": ["Payment Method", "Payment Provider"],
    "item_name": ["Item Name", "Product Name", "Line Item", "Item"],
    "item_sku": ["SKU", "Item SKU", "Product SKU"],
    "item_qty": ["Quantity", "Qty", "Item Quantity"],
    "item_price": ["Price", "Item Price", "Unit Price"],
    "shipping_total": ["Shipping", "Shipping Total", "Delivery"],
    "tax_total": ["Tax", "Tax Total", "VAT"],
    "discount_total": ["Discount", "Coupon Amount", "Discount Total"],
    "order_total": ["Total", "Order Total", "Grand Total"],
    "coupon_code": ["Coupon Code", "Coupon"],
}


def _map_status(wix_status):
    mapping = {
        "paid": "completed",
        "pending": "pending",
        "refunded": "refunded",
        "cancelled": "cancelled",
        "canceled": "cancelled",
        "partially refunded": "refunded",
        "partially paid": "processing",
        "not paid": "pending",
        "fulfilled": "completed",
        "unfulfilled": "processing",
    }
    return mapping.get(str(wix_status).strip().lower(), "processing")


def _payment_slug(method_title):
    m = str(method_title).lower()
    if "cod" in m or "cash on delivery" in m:
        return "cod"
    if "paypal" in m:
        return "paypal"
    if "stripe" in m:
        return "stripe"
    if "bank" in m or "bacs" in m or "direct" in m:
        return "bacs"
    return "other"


def convert_orders(in_path=ORDERS_IN, out_path=ORDERS_OUT, order_format="webtoffee"):
    if not os.path.exists(in_path):
        print(f"[skip] Orders: '{in_path}' not found.")
        return

    df = pd.read_csv(in_path, dtype=str).fillna("")

    mapping_report = []
    resolved = {}
    for field, cands in ORDER_CANDIDATES.items():
        found = _find_column(df, cands)
        resolved[field] = found
        mapping_report.append(f"  {field:18s} -> {found if found else '(not found - left blank)'}")

    order_id_col = resolved.get("order_id")
    if not order_id_col:
        # Fall back to row number as a synthetic order id (one row = one order)
        df["_synthetic_order_id"] = [str(i + 1) for i in range(len(df))]
        order_id_col = "_synthetic_order_id"
        print("        Warning: no order-number-like column found - treating each row as a separate order.")

    orders = []
    for order_id, group in df.groupby(order_id_col, sort=False):
        first = group.iloc[0]

        items = []
        for _, r in group.iterrows():
            name_cell = _first(r, ORDER_CANDIDATES["item_name"])
            sku_cell = _first(r, ORDER_CANDIDATES["item_sku"])
            qty_cell = _first(r, ORDER_CANDIDATES["item_qty"]) or "1"
            price_cell = _first(r, ORDER_CANDIDATES["item_price"]) or "0"

            # Split multi-item cells (Wix can export several items joined
            # with ';' or a newline in a single "Item Name" column).
            names = [n.strip() for n in re.split(r";|\n", name_cell) if n.strip()] or [""]
            if len(names) > 1:
                for n in names:
                    items.append({"name": n, "sku": sku_cell, "qty": "1", "price": price_cell})
            elif name_cell:
                items.append({"name": name_cell, "sku": sku_cell, "qty": qty_cell, "price": price_cell})

        billing_first = _first(first, ORDER_CANDIDATES["first_name"])
        billing_last = _first(first, ORDER_CANDIDATES["last_name"])
        if not billing_last and billing_first and " " in billing_first:
            billing_first, billing_last = billing_first.split(" ", 1)

        orders.append({
            "order_id": str(order_id),
            "order_date": _first(first, ORDER_CANDIDATES["order_date"]),
            "paid_date": "",
            "status": _map_status(_first(first, ORDER_CANDIDATES["status"])),
            "currency": _first(first, ORDER_CANDIDATES["currency"]),
            "customer_email": _first(first, ORDER_CANDIDATES["customer_email"]),
            "payment_method_title": _first(first, ORDER_CANDIDATES["payment_method"]),
            "billing_first_name": billing_first,
            "billing_last_name": billing_last,
            "billing_phone": _first(first, ORDER_CANDIDATES["phone"]),
            "billing_address_1": _first(first, ORDER_CANDIDATES["billing_address_1"]),
            "billing_address_2": "",
            "billing_postcode": _first(first, ORDER_CANDIDATES["billing_postcode"]),
            "billing_city": _first(first, ORDER_CANDIDATES["billing_city"]),
            "billing_state": _first(first, ORDER_CANDIDATES["billing_state"]),
            "billing_country": _first(first, ORDER_CANDIDATES["billing_country"]),
            "shipping_first_name": billing_first,
            "shipping_last_name": billing_last,
            "shipping_address_1": _first(first, ORDER_CANDIDATES["shipping_address_1"]) or _first(first, ORDER_CANDIDATES["billing_address_1"]),
            "shipping_address_2": "",
            "shipping_postcode": _first(first, ORDER_CANDIDATES["shipping_postcode"]) or _first(first, ORDER_CANDIDATES["billing_postcode"]),
            "shipping_city": _first(first, ORDER_CANDIDATES["shipping_city"]) or _first(first, ORDER_CANDIDATES["billing_city"]),
            "shipping_state": _first(first, ORDER_CANDIDATES["shipping_state"]) or _first(first, ORDER_CANDIDATES["billing_state"]),
            "shipping_country": _first(first, ORDER_CANDIDATES["shipping_country"]) or _first(first, ORDER_CANDIDATES["billing_country"]),
            "order_subtotal": "",
            "shipping_total": _first(first, ORDER_CANDIDATES["shipping_total"]) or "0",
            "tax_total": _first(first, ORDER_CANDIDATES["tax_total"]) or "0",
            "discount_total": _first(first, ORDER_CANDIDATES["discount_total"]) or "0",
            "order_total": _first(first, ORDER_CANDIDATES["order_total"]) or "0",
            "coupon_code": _first(first, ORDER_CANDIDATES["coupon_code"]),
            "items": items,
        })

    os.makedirs(OUTPUT_DIR, exist_ok=True)

    if order_format == "generic":
        rows = _render_generic(orders)
        headers = GENERIC_ORDER_HEADERS
        note = ("Format: generic/universal (one row per line item). Import with any plugin that "
                "supports custom column mapping (e.g. WP All Import, Ultimate CSV Importer) - map "
                "each column to its matching WooCommerce order/order-item field during import.")
    else:
        rows = _render_webtoffee(orders)
        headers = WEBTOFFEE_ORDER_HEADERS
        note = ("Format: WebToffee 'Order & Customer CSV Import/Export for WooCommerce' - import "
                "this file using that plugin's Order importer.")

    with open(out_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=headers)
        writer.writeheader()
        writer.writerows(rows)

    print(f"[done] Orders converted: {len(orders)} order(s) -> {out_path}")
    print(f"        {note}")

    report_path = os.path.join(OUTPUT_DIR, "column_mapping_report.txt")
    with open(report_path, "a", encoding="utf-8") as f:
        f.write("Orders column mapping (Wix column -> field):\n")
        f.write("\n".join(mapping_report) + "\n\n")
    print(f"        Column mapping used for this file was written to {report_path} - please check it, "
          f"especially billing/shipping address fields (Wix sometimes exports these as one combined "
          f"address string rather than separate street/city/state/zip columns).")


def _render_webtoffee(orders):
    rows = []
    for o in orders:
        row = {h: "" for h in WEBTOFFEE_ORDER_HEADERS}
        row.update({
            "order_id": o["order_id"],
            "order_number": o["order_id"],
            "order_date": o["order_date"],
            "paid_date": o["paid_date"],
            "status": o["status"],
            "shipping_total": o["shipping_total"],
            "tax_total": o["tax_total"],
            "discount_total": o["discount_total"],
            "cart_discount": o["discount_total"],
            "order_total": o["order_total"],
            "order_subtotal": o["order_subtotal"],
            "order_currency": o["currency"],
            "payment_method": _payment_slug(o["payment_method_title"]),
            "payment_method_title": o["payment_method_title"],
            "customer_user": o["customer_email"],
            "customer_email": o["customer_email"],
            "billing_first_name": o["billing_first_name"],
            "billing_last_name": o["billing_last_name"],
            "billing_email": o["customer_email"],
            "billing_phone": o["billing_phone"],
            "billing_address_1": o["billing_address_1"],
            "billing_address_2": o["billing_address_2"],
            "billing_postcode": o["billing_postcode"],
            "billing_city": o["billing_city"],
            "billing_state": o["billing_state"],
            "billing_country": o["billing_country"],
            "shipping_first_name": o["shipping_first_name"],
            "shipping_last_name": o["shipping_last_name"],
            "shipping_address_1": o["shipping_address_1"],
            "shipping_address_2": o["shipping_address_2"],
            "shipping_postcode": o["shipping_postcode"],
            "shipping_city": o["shipping_city"],
            "shipping_state": o["shipping_state"],
            "shipping_country": o["shipping_country"],
            "wt_import_key": o["order_id"],
            "coupon_items": o["coupon_code"],
        })
        for i, item in enumerate(o["items"], start=1):
            if i > 8:
                break
            qty = item.get("qty", "") or "1"
            price = item.get("price", "") or "0"
            try:
                line_total = round(float(qty) * float(price), 2)
            except ValueError:
                line_total = ""
            row[f"Product Item {i} Name"] = item.get("name", "")
            row[f"Product Item {i} id"] = ""
            row[f"Product Item {i} SKU"] = item.get("sku", "")
            row[f"Product Item {i} Quantity"] = qty
            row[f"Product Item {i} Total"] = line_total
            row[f"Product Item {i} Subtotal"] = line_total
            row[f"line_item_{i}"] = _encode_webtoffee_line_item(
                name=item.get("name", ""), sku=item.get("sku", ""), qty=qty, total=line_total
            )
        rows.append(row)
    return rows


def _encode_webtoffee_line_item(name, sku, qty, total):
    parts = [
        f"name:{name}",
        "product_id:0",
        f"sku:{sku}",
        f"quantity:{qty}",
        f"total:{total}",
        f"sub_total:{total}",
    ]
    return "|".join(parts)


def _render_generic(orders):
    rows = []
    for o in orders:
        base = {
            "order_id": o["order_id"],
            "order_date": o["order_date"],
            "paid_date": o["paid_date"],
            "status": o["status"],
            "currency": o["currency"],
            "customer_email": o["customer_email"],
            "payment_method_title": o["payment_method_title"],
            "billing_first_name": o["billing_first_name"],
            "billing_last_name": o["billing_last_name"],
            "billing_address_1": o["billing_address_1"],
            "billing_address_2": o["billing_address_2"],
            "billing_city": o["billing_city"],
            "billing_state": o["billing_state"],
            "billing_postcode": o["billing_postcode"],
            "billing_country": o["billing_country"],
            "billing_phone": o["billing_phone"],
            "shipping_first_name": o["shipping_first_name"],
            "shipping_last_name": o["shipping_last_name"],
            "shipping_address_1": o["shipping_address_1"],
            "shipping_address_2": o["shipping_address_2"],
            "shipping_city": o["shipping_city"],
            "shipping_state": o["shipping_state"],
            "shipping_postcode": o["shipping_postcode"],
            "shipping_country": o["shipping_country"],
            "order_subtotal": o["order_subtotal"],
            "shipping_total": o["shipping_total"],
            "tax_total": o["tax_total"],
            "discount_total": o["discount_total"],
            "order_total": o["order_total"],
            "coupon_code": o["coupon_code"],
        }
        items = o["items"] or [{"name": "", "sku": "", "qty": "", "price": ""}]
        for item in items:
            qty = item.get("qty", "") or ""
            price = item.get("price", "") or ""
            try:
                item_total = round(float(qty) * float(price), 2)
            except ValueError:
                item_total = ""
            row = dict(base)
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
    parser = argparse.ArgumentParser(
        description="Wix to WooCommerce Migration - Free Tool"
    )
    parser.add_argument(
        "--type",
        required=True,
        choices=["products", "customers", "orders", "all"],
        help="Which data to convert: products, customers, orders, or all",
    )
    parser.add_argument(
        "--placeholder-image",
        default=None,
        help="URL of a demo/placeholder image to use when a product's image URL fails the live check "
             "(default: leave blank / no image for that product).",
    )
    parser.add_argument(
        "--skip-image-check",
        action="store_true",
        help="Skip the live image URL check entirely and keep image URLs as-is (faster, but broken "
             "links may cause import errors).",
    )
    parser.add_argument(
        "--format",
        choices=["webtoffee", "generic"],
        default="webtoffee",
        help="Output format for customers AND orders. 'webtoffee' matches the WebToffee "
             "Order/Customer CSV Import plugin exactly (default, sets customer role correctly as "
             "'customer' not 'subscriber'). 'generic' produces plugin-agnostic columns for tools "
             "that let you map columns yourself (e.g. WP All Import).",
    )
    args = parser.parse_args()

    if not os.path.isdir(INPUT_DIR):
        print(f"Error: '{INPUT_DIR}' folder not found. Create it and place your Wix CSV exports inside.")
        sys.exit(1)

    # Reset the column mapping report at the start of each run.
    report_path = os.path.join(OUTPUT_DIR, "column_mapping_report.txt")
    if os.path.exists(report_path):
        os.remove(report_path)

    if args.type in ("products", "all"):
        convert_products(placeholder_image=args.placeholder_image, check_images=not args.skip_image_check)
    if args.type in ("customers", "all"):
        convert_customers(user_format=args.format)
    if args.type in ("orders", "all"):
        convert_orders(order_format=args.format)

    print("\nDone. Check the 'output' folder for your converted file(s).")
