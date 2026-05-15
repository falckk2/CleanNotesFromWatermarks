# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Purpose

Removes watermarks from piano sheet PDFs. Source files live in `Raw_notes/`, cleaned outputs go to `Clean_notes/`.

## Running the cleaner

```bash
python clean_watermarks.py
```

No dependencies to install — PyMuPDF (`fitz`) and Pillow are already present.

## Architecture

All logic is in `clean_watermarks.py`. It handles two distinct PDF types:

### Vector PDFs
Pages are drawn with PDF graphics operators. Watermarks are achromatic (gray) filled paths embedded in the content stream as `q ... <gray rg> ... Q` blocks. The music uses only pure black (`0 0 0 rg/RG`) and occasionally white, so any gray fill between ~0.05 and ~0.99 is unambiguously a watermark.

Removal: `_find_watermark_colors` detects all such grays via regex backreference. `_remove_vector_watermarks` then replaces every occurrence of those gray fill colors with white (`1 1 1 rg`), making the shapes invisible on the white background. This handles two watermark structures found in the wild: leaf `q/Q` blocks with a `cm` translation, and shapes drawn directly after `W* n` without their own `q/Q` wrapper. Fill color replacement is safe — the clip path geometry (`W* n`) ignores fill color entirely.

The cleaned stream is written back via `pdf.update_stream(xref, ...)` directly on each raw content-stream xref — **without** calling `page.clean_contents()` first. `clean_contents()` reformats numbers (e.g. `0.941176` → `.941176`) and collapses newlines, which would break both color detection and corrupt the coordinate system if the modified `read_contents()` output were written back to the xref.

### Image-based PDFs
Pages are composed of many JPEG tiles (typically ~34 per page) with no color operators in the content stream. The watermark is baked into the raster data as semi-transparent light gray text.

Removal: each page is re-rendered at 200 DPI via `page.get_pixmap()`, then `_whiten_watermark` sets any pixel with all channels > 200 to white. The result is saved as a JPEG-compressed single image per page in a new PDF.

### Detection
`_is_image_pdf` distinguishes the two types: a page is image-based when it has embedded images **and** no `rg`/`RG` color operators in its content stream.
