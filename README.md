We have created a free tool to convert Wix data into WooCommerce-compatible format.
You can use this tool to convert your product, customer, and order data into files that are ready to import into WooCommerce.
Once converted, you can simply upload the new data files to WooCommerce.

Please see the detailed instructions at **https://firstwireapp.com/blog/wix-to-woocommerce-migration-free-tool/**

See the code and guide below.

**Step 1 — Install Python (one-time setup)**

Python is the free program that runs the script. If you already have Python installed, skip to Step 2.

1. Go to python.org/downloads in your web browser.
2. Click the yellow "Download Python" button.
3. Open the downloaded file and run the installer.

**Important**

On the first install screen, tick the box that says
"Add Python to PATH" before clicking Install.

4. Click Install Now and wait for it to finish.

To check it worked, open your terminal (Command Prompt on Windows, Terminal on Mac) and type:
python --version

If you see a version number like "Python 3.12.0", you are ready for Step 2.

**Step 2 — Install the Required Add-ons**

The script needs one free add-on package to read CSV files. Open your terminal and type this single line:
pip install pandas

Press Enter and wait a few seconds for it to finish. You only need to do this once.

**Step 3 — Save Your Files in One Folder**

Create a new folder on your Desktop (for example, "Wix_to_WooCommerce_migration").
Inside it, create another folder called "input" — this is where all your Wix export files will go.
Your folder structure should look like this:
Wix_to_WooCommerce_migration/
wix_converter.py
input/
wix_products.csv
wix_contacts.csv
wix_orders.csv

Place the script file directly inside "Wix_to_WooCommerce_migration", and place your Wix CSV exports inside the "input" folder:

• input/wix_products.csv (your Wix product export — if migrating products)

• input/wix_contacts.csv (your Wix contacts export — if migrating customers)

• input/wix_orders.csv (your Wix order export — if migrating orders)

You do not need all three files. Only include the ones you want to convert.

**Step 4 — Run the Script**

1. Open your terminal.
2. Navigate to the folder you created. For example:
cd Desktop/Wix_to_WooCommerce_migration
3. Run the script by typing:

python wix_converter.py --type products (If you want convert only products)

python wix_converter.py --type orders (If you want convert only orders)

python wix_converter.py --type customers (If you want convert only customers)

python wix_converter.py --type all (If you want convert all (products, customers and orders) )

**Step 5 — Find Your Converted Files**

Once the script finishes, it creates a new folder called "output" inside your project folder. Open it to find:
File Name What It Contains
woocommerce_products.csv Your products, ready for WooCommerce
wordpress_users.csv Your customers, ready for WooCommerce
woocommerce_orders.csv Your orders, ready for the WebToffee import plugin

**Step 6 — Import Into WooCommerce**

Products

1. In WordPress Admin, go to Products → All Products.
2. Click the Import button (top, next to "Add New").
3. Choose the file woocommerce_products.csv and click Continue.
4. Map the columns if asked, then click Run the importer.

Customers

WordPress does not have a built-in customer/user CSV importer. Use the free WebToffee "Order & Customer CSV Import/Export for WooCommerce" plugin:

1. Go to WebToffee Import Export → Import.
2. Select User/Customer as the post type and choose wordpress_users.csv.
3. Map the columns and click Import.

Orders (needs one extra free plugin)

WooCommerce does not allow orders to be imported directly. You need the free WebToffee "Order & Customer CSV Import/Export for WooCommerce" plugin:

1. Import your products first — order line items are linked by SKU.
2. Go to WebToffee Import Export → Import → select Order as the post type.
3. Choose woocommerce_orders.csv and proceed through column mapping.
4. On Advanced Options, set "Link products using SKU instead of Product ID" to Yes.
5. Click Import.

**Troubleshooting — Common Questions**

Problem - Solution

"python is not recognized" Reinstall Python and make sure to tick "Add Python to PATH"

"No module named pandas" Run: pip install pandas

File not found Make sure the CSV file is in the same folder structure as described in Step 3, and that you typed the correct command as mentioned in Step 4.

Some images are missing in WooCommerce This happens when Wix image links are private/demo links or fail the live check — see output/missing_images_report.csv and upload those images manually

A billing/shipping field is empty in the output Open output/column_mapping_report.txt to see which Wix column (if any) was matched to that field

Order import fails Make sure you are using the WebToffee import plugin, not WooCommerce's built-in import — WooCommerce cannot import orders directly

Quick Reference — Every Time You Run It

1. Open terminal in your project folder
2. Type: python wix_converter.py --type all
3. Find your results in the output folder

That's it — no coding required. If you run into any issue not listed above, check that your CSV files were exported correctly from Wix and try again.

At FirstWire, we can do the complete migration and make sure that your new WooCommerce store is setup properly and optimized for Design, User Experience, Performance, SEO and CRO.

Please Contact Us for a custom proposal at https://firstwireapp.com/get-a-quotation/

You can also check our other WooCommerce Services at https://firstwireapp.com/e-commerce/woocommerce/
