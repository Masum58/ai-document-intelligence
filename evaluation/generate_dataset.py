import os, re, csv, json, random, shutil
from datetime import date, timedelta
import numpy as np
import cv2
import pymupdf
import pandas as pd
from PIL import Image

SEED = int(os.environ.get('SEED', 42))
DS = os.environ.get('DS', 'dataset')
random.seed(SEED)
np.random.seed(SEED)
OUT = DS + '/files'

SUPPLIERS = ["Northwind Traders", "Bluepeak Supplies Ltd", "Sunrise Electronics",
             "Greenfield Foods Co", "Atlas Office Solutions", "Pioneer Hardware",
             "Crescent Medical Supply", "Lakeside Furniture", "Summit Industrial Parts",
             "Harvest Moon Bakery", "Delta Print House", "Evergreen Packaging",
             "Meridian Tech Services", "Oakridge Stationers"]
CUSTOMERS = ["Orion Retail Group", "Maple Leaf Cafe", "Nadia Rahman", "Kevin OBrien",
             "Harbor Dental Clinic", "Tanvir Ahmed", "Riverside School", "Sofia Marino",
             "Brightway Consulting", "Daniel Foster", "Lotus Pharmacy", "Ayesha Khan"]
CARRIERS = ["DHL Express", "FedEx Freight", "UPS Ground", "SwiftLogistics", "Pathao Courier"]
STREETS = ["Oak Street", "Station Road", "Market Lane", "Hillcrest Avenue", "Canal Road"]
CITIES = ["Springfield", "Dhaka", "Leeds", "Austin", "Toronto", "Rotterdam"]
ITEMS = [("Ergonomic Office Chair", 90, 220), ("Wireless Mouse", 12, 40),
         ("Standing Desk", 250, 600), ("LED Monitor 24 inch", 110, 260),
         ("USB-C Docking Station", 60, 150), ("Laser Printer Toner", 35, 95),
         ("A4 Copy Paper Box", 18, 32), ("Mechanical Keyboard", 45, 130),
         ("Webcam HD", 25, 80), ("Network Switch 8 Port", 30, 90),
         ("Filing Cabinet", 85, 190), ("Desk Lamp", 15, 45),
         ("Whiteboard Large", 40, 120), ("Laptop Stand", 20, 60),
         ("Cable Organizer Kit", 8, 22), ("Noise Cancelling Headset", 55, 160)]

L = {
    1: dict(title="INVOICE", num="Invoice No", date="Date", sub="Subtotal", tax="Tax",
            ship="Shipping", disc="Discount", tot="Total", bill="Bill To"),
    2: dict(title="TAX INVOICE", num="Inv #", date="Issued", sub="Sub-total", tax="VAT",
            ship="Delivery", disc="Discount", tot="Amount Due", bill="Billed To"),
    3: dict(title="PROFORMA INVOICE", num="Invoice #", date="Invoice Date", sub="Subtotal",
            tax="Tax", ship="Shipping & Handling", disc="Discount", tot="Total Amount",
            bill="Bill To"),
}


def fmt(x):
    return f"{x:,.2f}"


def addr():
    return f"{random.randint(10, 999)} {random.choice(STREETS)}, {random.choice(CITIES)}"


def make_invoice(small):
    n = random.choice([1, 2, 3, 3, 4, 5, 6, 8] if small else [1, 2, 3, 3, 4, 5, 6, 8, 12, 14])
    items = []
    for name, lo, hi in random.sample(ITEMS, n):
        qty = random.randint(1, 10)
        price = round(random.uniform(lo, hi), 2)
        items.append({"description": name, "quantity": qty, "unit_price": price,
                      "amount": round(qty * price, 2)})
    subtotal = round(sum(i["amount"] for i in items), 2)
    rate = random.choice([0, 0, 0.05, 0.08, 0.1, 0.15])
    tax = round(subtotal * rate, 2) if rate else None
    shipping = random.choice([None, None, round(random.uniform(5, 40), 2)])
    discount = random.choice([None, None, None, round(subtotal * random.choice([0.05, 0.1]), 2)])
    total = round(subtotal + (tax or 0) + (shipping or 0) - (discount or 0), 2)

    supplier = random.choice(SUPPLIERS)
    customer = random.choice(CUSTOMERS)
    d = date(2023, 1, 1) + timedelta(days=random.randint(0, 1000))
    style = random.choice(["%Y-%m-%d", "%d %b %Y", "%B %d, %Y"])
    number = random.choice([f"INV-{random.randint(10000, 99999)}",
                            f"SI{random.randint(100000, 999999)}",
                            str(random.randint(100000, 999999))])
    inv = {
        "invoice_number": number, "invoice_date": d.isoformat(),
        "supplier_name": supplier, "customer_name": customer,
        "carrier_name": random.choice([None, random.choice(CARRIERS)]),
        "subtotal": subtotal, "tax": tax, "shipping": shipping, "discount": discount,
        "total": total, "currency": random.choice([None, random.choice(["USD", "EUR", "GBP", "BDT"])]),
        "line_items": items,
        "_date_str": d.strftime(style), "_addr": addr(), "_cust_addr": addr(),
        "_web": "www." + re.sub(r"[^a-z]", "", supplier.lower()) + ".com",
        "_ship_to": random.choice([c for c in CUSTOMERS if c != customer]), "_ship_addr": addr(),
    }
    defect = random.choices(["none", "no_number", "no_total", "bad_total", "no_customer"],
                            [60, 10, 8, 12, 10])[0]
    if defect == "no_number":
        inv["invoice_number"] = None
    elif defect == "no_total":
        inv["total"] = None
    elif defect == "bad_total":
        inv["total"] = round(total + random.choice([-1, 1]) * random.uniform(5, 80), 2)
    elif defect == "no_customer":
        inv["customer_name"] = None
    return inv, defect


def totals_list(inv, layout):
    lab = L[layout]
    rows = [(lab["sub"], inv["subtotal"], False)]
    if inv["tax"] is not None:
        rows.append((lab["tax"], inv["tax"], False))
    if inv["shipping"] is not None:
        rows.append((lab["ship"], inv["shipping"], False))
    if inv["discount"] is not None:
        rows.append((lab["disc"], inv["discount"], False))
    if inv["total"] is not None:
        rows.append((lab["tot"], inv["total"], True))
    return rows


def draw_pdf(inv, layout, path):
    lab = L[layout]
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)

    def t(x, y, s, size=10, bold=False, color=(0, 0, 0)):
        page.insert_text((x, y), str(s), fontsize=size,
                         fontname="hebo" if bold else "helv", color=color)

    if layout == 2:
        page.draw_rect(pymupdf.Rect(0, 0, 595, 60), color=None, fill=(0.15, 0.25, 0.5))
        t(40, 40, lab["title"], 20, True, (1, 1, 1))
        t(40, 815, f"Issued by {inv['supplier_name']} | {inv['_web']}", 9)
    else:
        t(40, 50, inv["supplier_name"], 16, True)
        t(40, 66, inv["_addr"], 9)
        t(40, 78, inv["_web"], 9)
        t(400, 50, lab["title"], 16, True)

    y = 95
    if inv["invoice_number"] is not None:
        t(400, y, f"{lab['num']}: {inv['invoice_number']}")
        y += 15
    t(400, y, f"{lab['date']}: {inv['_date_str']}")
    y += 15
    if inv["currency"]:
        t(400, y, f"Currency: {inv['currency']}")

    t(40, 115, lab["bill"], 10, True)
    if inv["customer_name"]:
        t(40, 130, inv["customer_name"])
        t(40, 143, inv["_cust_addr"], 9)
    if layout == 3:
        t(250, 115, "Ship To", 10, True)
        t(250, 130, inv["_ship_to"])
        t(250, 143, inv["_ship_addr"], 9)
    if inv["carrier_name"]:
        t(40, 170, f"Carrier: {inv['carrier_name']}")

    def header(yy):
        t(40, yy, "Description", 10, True)
        t(300, yy, "Price", 10, True)
        t(380, yy, "Qty", 10, True)
        t(460, yy, "Amount", 10, True)
        page.draw_line((40, yy + 5), (555, yy + 5))

    y = 200
    header(y)
    y += 22
    rowh = 40 if len(inv["line_items"]) >= 12 else 18
    for it in inv["line_items"]:
        if y > 760:
            page = doc.new_page(width=595, height=842)
            y = 60
            header(y)
            y += 22
        t(40, y, it["description"])
        t(300, y, fmt(it["unit_price"]))
        t(380, y, it["quantity"])
        t(460, y, fmt(it["amount"]))
        y += rowh

    y += 10
    if y > 700:
        page = doc.new_page(width=595, height=842)
        y = 60
    xl, xv = (40, 200) if layout == 2 else (380, 480)
    for label, val, bold in totals_list(inv, layout):
        shown = "-" + fmt(val) if label == lab["disc"] else fmt(val)
        t(xl, y, label, 10, bold)
        t(xv, y, shown, 10, bold)
        y += 16
    doc.save(path)


def sheet_parts(inv, layout):
    lab = L[layout]
    kv = [[lab["title"], None], ["Supplier", inv["supplier_name"]], ["Website", inv["_web"]],
          [lab["bill"], inv["customer_name"]]]
    if layout == 3:
        kv.append(["Ship To", inv["_ship_to"]])
    if inv["invoice_number"] is not None:
        kv.append([lab["num"], inv["invoice_number"]])
    kv.append([lab["date"], inv["_date_str"]])
    if inv["currency"]:
        kv.append(["Currency", inv["currency"]])
    if inv["carrier_name"]:
        kv.append(["Carrier", inv["carrier_name"]])
    items = [["Description", "Price", "Quantity", "Amount"]] + [
        [i["description"], i["unit_price"], i["quantity"], i["amount"]] for i in inv["line_items"]]
    tot = [[label, val] for label, val, _ in totals_list(inv, layout)]
    return kv, items, tot


def write_xlsx(inv, layout, path, variant):
    kv, items, tot = sheet_parts(inv, layout)
    with pd.ExcelWriter(path) as w:
        if variant == 0:
            pd.DataFrame(kv + [[]] + items + [[]] + tot).to_excel(
                w, sheet_name="Invoice", header=False, index=False)
        else:
            pd.DataFrame(kv + [[]] + tot).to_excel(w, sheet_name="Invoice", header=False, index=False)
            pd.DataFrame(items).to_excel(w, sheet_name="Items", header=False, index=False)
            pd.DataFrame().to_excel(w, sheet_name="Notes")


def write_csv(inv, layout, path):
    kv, items, tot = sheet_parts(inv, layout)
    with open(path, "w", newline="", encoding=random.choice(["utf-8", "utf-8-sig"])) as f:
        csv.writer(f, delimiter=random.choice([",", ";"])).writerows(kv + [[]] + items + [[]] + tot)


def render(pdf_path, dpi):
    imgs = []
    for p in pymupdf.open(pdf_path):
        pix = p.get_pixmap(dpi=dpi, alpha=False)
        arr = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width, 3)
        imgs.append(cv2.cvtColor(arr, cv2.COLOR_RGB2BGR))
    return imgs


def degrade(img, poor):
    h, w = img.shape[:2]
    M = cv2.getRotationMatrix2D((w / 2, h / 2), random.uniform(-3, 3), 1.0)
    out = cv2.warpAffine(img, M, (w, h), borderValue=(255, 255, 255))
    k = 5 if poor else random.choice([1, 3])
    if k > 1:
        out = cv2.GaussianBlur(out, (k, k), 0)
    sigma = 18 if poor else random.uniform(4, 12)
    noise = np.random.normal(0, sigma, out.shape)
    return np.clip(out.astype(np.float32) + noise, 0, 255).astype(np.uint8)


def imgs_to_pdf(imgs, path):
    doc = pymupdf.open()
    for im in imgs:
        page = doc.new_page(width=595, height=842)
        ok, buf = cv2.imencode(".png", im)
        page.insert_image(page.rect, stream=buf.tobytes())
    doc.save(path)


def main():
    shutil.rmtree(DS, ignore_errors=True)
    os.makedirs(OUT)
    fmts = (["digital_pdf"] * 20 + ["scanned_pdf"] * 8 + ["image_png"] * 3 + ["image_jpg"] * 3
            + ["image_tiff"] * 2 + ["xlsx"] * 7 + ["csv"] * 5)
    random.shuffle(fmts)
    ext = {"digital_pdf": "pdf", "scanned_pdf": "pdf", "image_png": "png", "image_jpg": "jpg",
           "image_tiff": "tiff", "xlsx": "xlsx", "csv": "csv"}
    labels = {}
    for i, f in enumerate(fmts, 1):
        layout = (i % 3) + 1
        inv, defect = make_invoice(small=f in ("image_png", "image_jpg"))
        name = f"inv_{i:03d}_{f}.{ext[f]}"
        path = os.path.join(OUT, name)
        poor = False
        if f == "digital_pdf":
            draw_pdf(inv, layout, path)
        elif f == "xlsx":
            write_xlsx(inv, layout, path, variant=i % 2)
        elif f == "csv":
            write_csv(inv, layout, path)
        else:
            poor = random.random() < 0.2
            tmp = os.path.join(OUT, "_tmp.pdf")
            draw_pdf(inv, layout, tmp)
            imgs = [degrade(im, poor) for im in render(tmp, 110 if poor else 150)]
            os.remove(tmp)
            if f == "scanned_pdf":
                imgs_to_pdf(imgs, path)
            elif f == "image_png":
                cv2.imwrite(path, imgs[0])
            elif f == "image_jpg":
                cv2.imwrite(path, imgs[0], [cv2.IMWRITE_JPEG_QUALITY, 45])
            else:
                ims = [Image.fromarray(cv2.cvtColor(x, cv2.COLOR_BGR2RGB)) for x in imgs]
                ims[0].save(path, save_all=True, append_images=ims[1:])
        truth = {k: v for k, v in inv.items() if not k.startswith("_") and k != "line_items"}
        truth["line_item_amounts"] = [it["amount"] for it in inv["line_items"]]
        truth.update({"format": f, "layout": layout, "defect": defect,
                      "expected_review": defect != "none", "quality": "poor" if poor else "normal"})
        labels[name] = truth
    json.dump(labels, open(DS + "/labels.json", "w"), indent=2)
    from collections import Counter
    print("generated", len(labels), "documents")
    print("formats:", dict(Counter(v["format"] for v in labels.values())))
    print("defects:", dict(Counter(v["defect"] for v in labels.values())))
    print("poor quality scans:", sum(v["quality"] == "poor" for v in labels.values()))


main()
