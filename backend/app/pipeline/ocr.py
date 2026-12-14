import io
import cv2
import numpy as np
import pytesseract
from PIL import Image, ImageSequence


def _deskew(binary):
    """Pick the rotation (-10..10 deg) that makes text rows sharpest."""
    small = cv2.resize(binary, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)
    h, w = small.shape
    best_angle, best_score = 0.0, -1.0
    for angle in np.arange(-10, 10.5, 0.5):
        matrix = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        rot = cv2.warpAffine(small, matrix, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        score = np.var(rot.sum(axis=1))
        if score > best_score:
            best_angle, best_score = angle, score
    return best_angle


def preprocess(img_bgr):
    """Grayscale, upscale small scans, denoise, adaptive binarize, and deskew."""
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if max(h, w) < 1600:
        gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
    binary = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 31, 15
    )
    inv = 255 - binary
    angle = _deskew(inv)
    if abs(angle) >= 0.5:
        hh, ww = binary.shape
        matrix = cv2.getRotationMatrix2D((ww / 2, hh / 2), angle, 1.0)
        binary = cv2.warpAffine(
            binary, matrix, (ww, hh), flags=cv2.INTER_CUBIC, borderValue=255
        )
    return binary, angle


def _reconstruct_text(data):
    """Rebuild line-structured text from pytesseract image_to_data output."""
    lines = []
    current_key = None
    current_words = []
    for block, par, line, txt in zip(
        data["block_num"], data["par_num"], data["line_num"], data["text"]
    ):
        word = txt.strip()
        if not word:
            continue
        key = (block, par, line)
        if key != current_key:
            if current_words:
                lines.append(" ".join(current_words))
            current_key = key
            current_words = [word]
        else:
            current_words.append(word)
    if current_words:
        lines.append(" ".join(current_words))
    return "\n".join(lines)


def ocr_array(img_bgr, lang="eng"):
    """Run OCR on a BGR numpy image and return text, confidence, word count, deskew angle."""
    processed, angle = preprocess(img_bgr)
    data = pytesseract.image_to_data(
        processed, lang=lang, config="--psm 6", output_type=pytesseract.Output.DICT
    )
    confs = [
        float(c)
        for c, t in zip(data["conf"], data["text"])
        if t.strip() and float(c) >= 0
    ]
    text = _reconstruct_text(data)
    return {
        "text": text,
        "confidence": round(sum(confs) / len(confs), 1) if confs else 0.0,
        "words": len(confs),
        "deskew_angle": float(angle),
    }


def pil_to_bgr(pil_img):
    return cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)


def ocr_image_file(path):
    """Handle JPG/PNG/TIFF (including multi-page TIFF). Returns per-page OCR results."""
    pages = []
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            pages.append(ocr_array(pil_to_bgr(frame.copy())))
    return pages


def ocr_pdf_page(page, dpi=300):
    """Run OCR on a PyMuPDF page object rendered at the requested DPI."""
    png = page.get_pixmap(dpi=dpi).tobytes("png")
    return ocr_array(pil_to_bgr(Image.open(io.BytesIO(png))))
