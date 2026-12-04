from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class PreprocessResult:
    image: np.ndarray
    original_width: int
    original_height: int
    processed_width: int
    processed_height: int
    scale_x: float
    scale_y: float
    skew_angle_deg: float
    profile: str


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small skew angle in degrees using minAreaRect on foreground pixels."""
    inv = cv2.bitwise_not(gray)
    thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 50:
        return 0.0
    angle = cv2.minAreaRect(coords)[-1]
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    if abs(angle) < 0.3 or abs(angle) > 15.0:
        return 0.0
    return float(angle)


def preprocess_for_ocr(image_path: Path, profile: str = "standard", max_side: int = 2400) -> PreprocessResult:
    """
    Prepare an invoice image for OCR without destroying thin characters.
    Tracks scale factors so OCR boxes map back to original preview coordinates.
    """
    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError(f"Could not read image at {image_path}")

    orig_h, orig_w = img.shape[:2]
    working = img.copy()

    # Aspect-ratio-preserving resize if too small or oversized
    longest = max(orig_h, orig_w)
    scale = 1.0
    if longest < 1200:
        scale = 1400.0 / longest
    elif longest > max_side:
        scale = max_side / longest

    if abs(scale - 1.0) > 1e-3:
        new_w = max(1, int(round(orig_w * scale)))
        new_h = max(1, int(round(orig_h * scale)))
        interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        working = cv2.resize(working, (new_w, new_h), interpolation=interp)

    gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
    skew = estimate_skew_angle(gray)
    if abs(skew) > 0.3:
        h, w = working.shape[:2]
        center = (w // 2, h // 2)
        rot_mat = cv2.getRotationMatrix2D(center, skew, 1.0)
        working = cv2.warpAffine(
            working,
            rot_mat,
            (w, h),
            flags=cv2.INTER_CUBIC,
            borderMode=cv2.BORDER_REPLICATE,
        )
        gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)

    if profile == "contrast":
        denoised = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
        clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
        enhanced = clahe.apply(denoised)
        working = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
    else:
        # Gentle bilateral filter preserves edges of small batch/expiry digits
        working = cv2.bilateralFilter(working, d=5, sigmaColor=25, sigmaSpace=25)

    proc_h, proc_w = working.shape[:2]
    return PreprocessResult(
        image=working,
        original_width=orig_w,
        original_height=orig_h,
        processed_width=proc_w,
        processed_height=proc_h,
        scale_x=orig_w / proc_w,
        scale_y=orig_h / proc_h,
        skew_angle_deg=skew,
        profile=profile,
    )
