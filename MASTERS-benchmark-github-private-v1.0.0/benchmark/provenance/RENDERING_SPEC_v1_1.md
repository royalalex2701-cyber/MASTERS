# Frozen input package v1.1 rendering specification

## Status

- Benchmark version: 1.1
- Package state: FROZEN
- Pages: 182
- Papers: 93
- Source PDFs: 105

## Single-page PDF

- One source page is copied into one PDF with pypdf 6.10.0.
- MediaBox, CropBox, page rotation, page resources and content streams are preserved.
- The page is not rasterized, deskewed, cropped, cleaned or enhanced.

## PNG

- Renderer: pdftoppm version 26.07.0
- Resolution: 300 DPI
- Page boundary: CropBox
- Output: RGB PNG
- No deskew, denoising, contrast enhancement, binarization, manual cropping or post-render resizing.

## Validation

- All source PDF SHA-256 values match the frozen selection file.
- Every selected page number is within its source PDF page range.
- Every exported PDF contains exactly one page.
- All 182 extracted PDFs produced pixel-identical renders to their source pages at the frozen rendering settings.
- The contact sheets contain every selected page for visual review.

## Change control

Do not add, remove or rebalance pages in version 1.1. A confirmed error requires a new patch version, an updated manifest and a changelog entry. Changing renderer, DPI, CropBox handling or preprocessing requires a new benchmark version.

## Redistribution

This local package includes page extracts from journal articles. Before public distribution, confirm redistribution rights. If rights are unclear, release hashes, page locators, metadata and acquisition instructions instead of the PDF/PNG assets.
