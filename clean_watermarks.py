"""
Removes watermarks from piano sheet PDFs.

Two PDF types are handled:
  - Vector PDFs: watermarks are drawn as achromatic (gray) q/Q path blocks
    in the content stream. All such blocks are removed cleanly.
  - Image PDFs: each page is a stack of JPEG tiles. Pages are re-rendered at
    high DPI and light-gray watermark pixels are whitened via thresholding.
"""

import io
import os
import re
import sys

import fitz
from PIL import Image
import numpy as np

if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
    sys.stdout.reconfigure(encoding="utf-8")

RAW_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Raw_notes")
CLEAN_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "Clean_notes")

# Pixels with brightness above this (0-255) are treated as watermark-on-white
# and converted to pure white. Music notes are < 80, so 200 is a safe cutoff.
IMAGE_WM_THRESHOLD = 200

# Minimum gray value (0-1 float) to be considered a non-black fill.
# Anything above this and below 0.99 (non-white) is treated as watermark gray.
GRAY_MIN = 0.05
GRAY_MAX = 0.99


# ---------------------------------------------------------------------------
# Vector PDF handling
# ---------------------------------------------------------------------------

def _find_watermark_colors(content: str) -> set[str]:
    """Return all achromatic (gray) fill-color strings that are not black or white."""
    colors = set()
    for m in re.finditer(r"([\d.]+) \1 \1 rg", content):
        val = float(m.group(1))
        if GRAY_MIN < val < GRAY_MAX:
            colors.add(m.group(0))
    return colors


def _remove_vector_watermarks(content: str) -> tuple[str, int]:
    """Make all watermark shapes invisible by replacing their fill color with white.

    Watermarks use achromatic gray fill colors (rg operator). Replacing those
    colors with white (1 1 1 rg) renders the shapes invisible on the white
    page background. This handles all watermark types:
      - leaf q/Q blocks with a cm translation
      - shapes drawn directly after W* n without their own q/Q wrapper
    The clip path geometry (W* n) is unaffected — only the fill color changes.
    """
    wm_colors = _find_watermark_colors(content)
    if not wm_colors:
        return content, 0
    total = 0
    white = "1.000000 1.000000 1.000000 rg"
    for color in wm_colors:
        n = content.count(color)
        if n:
            content = content.replace(color, white)
            total += n
    return content, total


def clean_vector_pdf(pdf: fitz.Document) -> int:
    """Remove vector watermarks from all pages. Returns total shapes removed."""
    total = 0
    for page in pdf:
        # Each page may have several content stream xrefs; process them individually.
        # Avoid clean_contents() — it reformats numbers and collapses newlines,
        # breaking both color detection and the q/Q block regex.
        for xref in page.get_contents():
            raw = pdf.xref_stream(xref)
            if not raw:
                continue
            content = raw.decode("latin-1")
            cleaned, count = _remove_vector_watermarks(content)
            if count == 0:
                continue
            pdf.update_stream(xref, cleaned.encode("latin-1"))
            total += count
    return total


# ---------------------------------------------------------------------------
# Image PDF handling
# ---------------------------------------------------------------------------

def _whiten_watermark(img: Image.Image) -> Image.Image:
    """Convert light-gray watermark pixels to white, leaving dark notes intact."""
    arr = np.array(img, dtype=np.uint8)
    # Mask: pixels where all channels are above the threshold (watermark-on-white)
    mask = np.all(arr > IMAGE_WM_THRESHOLD, axis=2)
    arr[mask] = 255
    return Image.fromarray(arr)


def clean_image_pdf(src_path: str, dst_path: str) -> int:
    """
    Re-render each page at 200 DPI, remove light-gray watermark pixels,
    and write a new single-image-per-page PDF.
    Returns total pages processed.
    """
    src_pdf = fitz.open(src_path)
    dst_pdf = fitz.open()

    for page in src_pdf:
        pix = page.get_pixmap(dpi=200)
        img = Image.frombytes("RGB", [pix.width, pix.height], pix.samples)
        img = _whiten_watermark(img)

        img_bytes = io.BytesIO()
        img.save(img_bytes, format="JPEG", quality=95)
        img_bytes.seek(0)

        rect = page.rect
        new_page = dst_pdf.new_page(width=rect.width, height=rect.height)
        new_page.insert_image(rect, stream=img_bytes.read())

    page_count = len(src_pdf)
    dst_pdf.save(dst_path, garbage=4, deflate=True)
    dst_pdf.close()
    src_pdf.close()
    return page_count


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def _is_image_pdf(pdf: fitz.Document) -> bool:
    """Return True if the PDF's pages are primarily composed of raster images."""
    if len(pdf) == 0:
        return False
    page = pdf[0]
    raw = page.read_contents()
    content = raw.decode("latin-1") if raw else ""
    # Image PDFs have many embedded images and no color operators
    return bool(page.get_images()) and "rg" not in content and "RG" not in content


def process_file(src_path: str, dst_path: str) -> None:
    pdf = fitz.open(src_path)
    name = os.path.basename(src_path)

    if _is_image_pdf(pdf):
        pdf.close()
        pages = clean_image_pdf(src_path, dst_path)
        print(f"  {name}: image-based, processed {pages} page(s)")
    else:
        removed = clean_vector_pdf(pdf)
        pdf.save(dst_path, garbage=4, deflate=True)
        pdf.close()
        if removed:
            print(f"  {name}: removed {removed} watermark vector shape(s)")
        else:
            print(f"  {name}: no watermarks found, copied as-is")


def main() -> None:
    os.makedirs(CLEAN_DIR, exist_ok=True)
    pdfs = sorted(f for f in os.listdir(RAW_DIR) if f.lower().endswith(".pdf"))
    if not pdfs:
        print("No PDF files found in Raw_notes/")
        return
    print(f"Processing {len(pdfs)} file(s)...\n")
    for name in pdfs:
        process_file(
            os.path.join(RAW_DIR, name),
            os.path.join(CLEAN_DIR, name),
        )
    print(f"\nDone. Clean files saved to: {CLEAN_DIR}")


if __name__ == "__main__":
    main()
