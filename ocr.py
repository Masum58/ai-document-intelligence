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
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        rot = cv2.warpAffine(small, M, (w, h), flags=cv2.INTER_NEAREST, borderValue=0)
        score = np.var(rot.sum(axis=1))
        if score > best_score:
            best_angle, best_score = angle, score
    return best_angle


def preprocess(img_bgr):
    gray = cv2.cvtColor(img_bgr, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    if max(h, w) < 1600:  # upscale small images
        gray = cv2.resize(gray, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC)
    gray = cv2.fastNlMeansDenoising(gray, None, 10, 7, 21)
    binary = cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C,
                                   cv2.THRESH_BINARY, 31, 15)
    inv = 255 - binary  # text = white, for deskew scoring
    angle = _deskew(inv)
    if abs(angle) >= 0.5:
        hh, ww = binary.shape
        M = cv2.getRotationMatrix2D((ww / 2, hh / 2), angle, 1.0)
        binary = cv2.warpAffine(binary, M, (ww, hh), flags=cv2.INTER_CUBIC,
                                borderValue=255)
    return binary, angle


def ocr_array(img_bgr, lang="eng"):
    """Returns dict: text, confidence (0-100), words, deskew_angle."""
    processed, angle = preprocess(img_bgr)
    data = pytesseract.image_to_data(processed, lang=lang, config="--psm 6",
                                     output_type=pytesseract.Output.DICT)
    confs = [float(c) for c, t in zip(data["conf"], data["text"])
             if t.strip() and float(c) >= 0]
    text = pytesseract.image_to_string(processed, lang=lang, config="--psm 6")
    return {
        "text": text,
        "confidence": round(sum(confs) / len(confs), 1) if confs else 0.0,
        "words": len(confs),
        "deskew_angle": float(angle),
    }


def pil_to_bgr(pil_img):
    return cv2.cvtColor(np.array(pil_img.convert("RGB")), cv2.COLOR_RGB2BGR)


def ocr_image_file(path):
    """Handles JPG/PNG/TIFF (multi-page TIFF too). Returns list of per-page results."""
    pages = []
    with Image.open(path) as im:
        for frame in ImageSequence.Iterator(im):
            pages.append(ocr_array(pil_to_bgr(frame.copy())))
    return pages


def ocr_pdf_page(page, dpi=300):
    """page = a pymupdf page object."""
    png = page.get_pixmap(dpi=dpi).tobytes("png")
    return ocr_array(pil_to_bgr(Image.open(io.BytesIO(png))))
