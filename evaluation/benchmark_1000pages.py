import os
import resource
import tempfile
import time

import pymupdf
from PIL import Image, ImageDraw

from app.pipeline.pdf_stream import segment_pages_into_invoices, stream_pdf_pages


def _rss_mb() -> float:
    # Linux getrusage ru_maxrss is in KB
    return round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss / 1024, 2)


def run_benchmark():
    with tempfile.TemporaryDirectory() as td:
        # 1. 1,000-page digital multi-invoice PDF (250 invoices x 4 pages)
        pdf_1000 = os.path.join(td, "batch_1000_pages.pdf")
        doc = pymupdf.open()
        for inv_idx in range(1, 251):
            for p in range(1, 5):
                page = doc.new_page()
                txt = (
                    f"TAX INVOICE\n"
                    f"Invoice #: INV-{10000 + inv_idx}\n"
                    f"Page {p} of 4\n"
                    f"Supplier: Northwind Traders\n"
                    f"Bill To: Client {inv_idx}\n"
                    f"Line item {p}: Wireless Keyboard 2 x 45.00 = 90.00\n"
                )
                if p == 4:
                    txt += "Subtotal: 360.00\nTax: 36.00\nTotal: 396.00 USD\n"
                page.insert_text((50, 50), txt)
        doc.save(pdf_1000)
        doc.close()

        t0 = time.perf_counter()
        streamed = stream_pdf_pages(pdf_1000, batch_size=50)
        segments = segment_pages_into_invoices(streamed["pages"])
        elapsed_digital = time.perf_counter() - t0

        print(
            f"[1000-Page Digital PDF] pages={streamed['total_pages']} "
            f"segments_detected={len(segments)}/250 "
            f"time={elapsed_digital:.3f}s "
            f"throughput={streamed['total_pages'] / elapsed_digital:.1f} pages/s "
            f"peak_rss={_rss_mb()} MB"
        )

        # 2. 20-page scanned OCR PDF (parallel ThreadPoolExecutor @ 300 DPI)
        img_path = os.path.join(td, "scan_tpl.png")
        img = Image.new("RGB", (1200, 500), "white")
        draw = ImageDraw.Draw(img)
        for idx, line in enumerate(
            [
                "TAX INVOICE",
                "Invoice #: INV-SCAN-01",
                "Supplier: Sunrise Electronics",
                "Bill To: Nadia Rahman",
                "Subtotal: 100.00  Tax: 10.00  Total: 110.00 USD",
            ]
        ):
            draw.text((50, 40 + idx * 60), line, fill="black")
        img.save(img_path)

        scan_pdf = os.path.join(td, "scanned_20_pages.pdf")
        sdoc = pymupdf.open()
        img_pdf = pymupdf.open(img_path)
        one_page_bytes = img_pdf.convert_to_pdf()
        img_pdf.close()
        for _ in range(20):
            one_doc = pymupdf.open("pdf", one_page_bytes)
            sdoc.insert_pdf(one_doc)
            one_doc.close()
        sdoc.save(scan_pdf)
        sdoc.close()

        t1 = time.perf_counter()
        ocr_streamed = stream_pdf_pages(scan_pdf, batch_size=10, max_workers=4)
        elapsed_ocr = time.perf_counter() - t1

        print(
            f"[20-Page Scanned OCR PDF (4 threads)] pages={ocr_streamed['total_pages']} "
            f"avg_ocr_conf={ocr_streamed['ocr_confidence']} "
            f"time={elapsed_ocr:.2f}s "
            f"throughput={ocr_streamed['total_pages'] / elapsed_ocr:.2f} pages/s "
            f"peak_rss={_rss_mb()} MB"
        )


if __name__ == "__main__":
    run_benchmark()
