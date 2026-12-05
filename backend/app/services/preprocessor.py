from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np


@dataclass
class ImageQualityReport:
    sharpness_var: float
    contrast_std: float
    is_blurry: bool
    is_low_contrast: bool
    recommended_profile: str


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
    inv_affine: np.ndarray | None
    profile: str
    quality: ImageQualityReport | None = None
    decode_ms: int = 0
    preprocess_ms: int = 0


def assess_image_quality(gray: np.ndarray) -> ImageQualityReport:
    """Fast OpenCV quality assessment (Laplacian sharpness + RMS contrast) to guide Adaptive OCR routing."""
    sharpness = float(cv2.Laplacian(gray, cv2.CV_64F).var())
    contrast = float(gray.std())
    is_blurry = sharpness < 120.0
    is_low_contrast = contrast < 35.0
    if is_low_contrast:
        rec = "contrast"
    elif is_blurry:
        rec = "sharpen"
    else:
        rec = "standard"
    return ImageQualityReport(
        sharpness_var=round(sharpness, 2),
        contrast_std=round(contrast, 2),
        is_blurry=is_blurry,
        is_low_contrast=is_low_contrast,
        recommended_profile=rec,
    )


def estimate_skew_angle(gray: np.ndarray) -> float:
    """Estimate small skew angle in degrees using foreground bounding geometry."""
    inv = cv2.bitwise_not(gray)
    thresh = cv2.threshold(inv, 0, 255, cv2.THRESH_BINARY | cv2.THRESH_OTSU)[1]

    # Prefer horizontal line segments via HoughLinesP for clean invoice deskewing
    edges = cv2.Canny(gray, 50, 150, apertureSize=3)
    lines = cv2.HoughLinesP(edges, 1, np.pi / 180, threshold=100, minLineLength=120, maxLineGap=15)
    if lines is not None and len(lines) >= 3:
        angles: list[float] = []
        for line in lines[:, 0]:
            x1, y1, x2, y2 = line
            dx = x2 - x1
            dy = y2 - y1
            if abs(dx) < 20:
                continue
            ang = float(np.degrees(np.arctan2(dy, dx)))
            if -12.0 <= ang <= 12.0:
                angles.append(ang)
        if len(angles) >= 3:
            median_ang = float(np.median(angles))
            if 0.35 <= abs(median_ang) <= 12.0:
                return median_ang
            return 0.0

    # Fallback: minAreaRect on foreground text pixels
    coords = np.column_stack(np.where(thresh > 0))
    if len(coords) < 120:
        return 0.0
    angle = float(cv2.minAreaRect(coords)[-1])
    if angle < -45:
        angle = -(90 + angle)
    else:
        angle = -angle
    if abs(angle) < 0.35 or abs(angle) > 12.0:
        return 0.0
    return angle


def map_box_to_original(bbox: list[float], prep: PreprocessResult) -> list[float]:
    """Map [x0, y0, x1, y1] from preprocessed image coordinates back to source preview pixels."""
    x0, y0, x1, y1 = bbox
    corners = np.array(
        [
            [x0, y0, 1.0],
            [x1, y0, 1.0],
            [x1, y1, 1.0],
            [x0, y1, 1.0],
        ],
        dtype=np.float64,
    )

    if prep.inv_affine is not None:
        mapped = corners @ prep.inv_affine.T
    else:
        mapped = corners[:, :2]

    xs = mapped[:, 0] * prep.scale_x
    ys = mapped[:, 1] * prep.scale_y
    return [
        round(max(0.0, float(xs.min())), 2),
        round(max(0.0, float(ys.min())), 2),
        round(min(float(prep.original_width), float(xs.max())), 2),
        round(min(float(prep.original_height), float(ys.max())), 2),
    ]


def rotate_image_file_90(image_path: Path, clockwise_deg: int) -> tuple[int, int]:
    """Rotate an image file on disk by 90, 180, or 270 degrees clockwise and return new (w, h)."""
    deg = clockwise_deg % 360
    if deg == 0:
        img = cv2.imread(str(image_path))
        if img is None:
            raise ValueError(f"Unable to read image: {image_path}")
        return img.shape[1], img.shape[0]

    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError(f"Unable to read image: {image_path}")

    code_map = {
        90: cv2.ROTATE_90_CLOCKWISE,
        180: cv2.ROTATE_180,
        270: cv2.ROTATE_90_COUNTERCLOCKWISE,
    }
    rotated = cv2.rotate(img, code_map[deg])
    cv2.imwrite(str(image_path), rotated)
    return rotated.shape[1], rotated.shape[0]


def preprocess_for_ocr(
    image_path: Path, profile: str = "standard", max_side: int | None = None,
    *, report_quality: bool = True,
) -> PreprocessResult:
    """
    Prepare an invoice image for OCR without destroying thin characters.
    Tracks exact scale and inverse-affine transforms so OCR boxes map 1:1 to source preview coordinates.
    """
    import time
    from app.core.config import settings

    effective_max_side = max_side if max_side is not None else settings.max_preprocess_side
    t_dec = time.perf_counter()
    img = cv2.imread(str(image_path))
    if img is None:
        raise ValueError(f"Could not read image at {image_path}")
    decode_ms = int((time.perf_counter() - t_dec) * 1000)

    t_prep = time.perf_counter()
    orig_h, orig_w = img.shape[:2]
    working = img

    # Aspect-ratio-preserving resize
    longest = max(orig_h, orig_w)
    scale = 1.0
    if longest < 1200:
        scale = 1400.0 / longest
    elif longest > effective_max_side:
        scale = effective_max_side / longest

    if abs(scale - 1.0) > 1e-3:
        new_w = max(1, int(round(orig_w * scale)))
        new_h = max(1, int(round(orig_h * scale)))
        interp = cv2.INTER_CUBIC if scale > 1.0 else cv2.INTER_AREA
        working = cv2.resize(working, (new_w, new_h), interpolation=interp)

    resized_h, resized_w = working.shape[:2]
    gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)
    quality = assess_image_quality(gray) if report_quality or profile != "rapid" else None
    resolved_profile = quality.recommended_profile if profile == "auto" else profile

    skew = 0.0
    inv_affine: np.ndarray | None = None
    if resolved_profile != "rapid":
        skew = estimate_skew_angle(gray)
        if abs(skew) >= 0.35:
            center = (resized_w / 2.0, resized_h / 2.0)
            rot_mat = cv2.getRotationMatrix2D(center, skew, 1.0)
            inv_affine = cv2.invertAffineTransform(rot_mat)
            working = cv2.warpAffine(
                working,
                rot_mat,
                (resized_w, resized_h),
                flags=cv2.INTER_CUBIC,
                borderMode=cv2.BORDER_REPLICATE,
            )
            gray = cv2.cvtColor(working, cv2.COLOR_BGR2GRAY)

    if resolved_profile == "contrast":
        denoised = cv2.fastNlMeansDenoising(gray, None, h=7, templateWindowSize=7, searchWindowSize=21)
        clahe = cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
        enhanced = clahe.apply(denoised)
        working = cv2.cvtColor(enhanced, cv2.COLOR_GRAY2BGR)
    elif resolved_profile == "sharpen":
        clahe = cv2.createCLAHE(clipLimit=1.6, tileGridSize=(8, 8))
        l_img = clahe.apply(gray)
        blur = cv2.GaussianBlur(l_img, (0, 0), sigmaX=1.5)
        sharp = cv2.addWeighted(l_img, 1.45, blur, -0.45, 0)
        working = cv2.cvtColor(sharp, cv2.COLOR_GRAY2BGR)
    elif resolved_profile == "rapid" or not (quality.is_blurry or quality.is_low_contrast):
        # Clean high-contrast images keep crisp native edges without slow smoothing filters
        pass
    else:
        working = cv2.bilateralFilter(working, d=5, sigmaColor=25, sigmaSpace=25)

    proc_h, proc_w = working.shape[:2]
    preprocess_ms = int((time.perf_counter() - t_prep) * 1000)
    return PreprocessResult(
        image=working,
        original_width=orig_w,
        original_height=orig_h,
        processed_width=proc_w,
        processed_height=proc_h,
        scale_x=orig_w / resized_w,
        scale_y=orig_h / resized_h,
        skew_angle_deg=round(skew, 3),
        inv_affine=inv_affine,
        profile=resolved_profile,
        quality=quality,
        decode_ms=decode_ms,
        preprocess_ms=preprocess_ms,
    )
