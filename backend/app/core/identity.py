"""Farmer identity: NIN handling and the profile-photo check.

What this does, honestly:
- A NIN is stored encrypted, and as a keyed hash so one NIN cannot be used on two accounts.
- The photo check confirms the picture shows exactly one clear, front-facing human face. It does NOT
  identify the person and it cannot prove the person is alive (a photo of a photo can pass).
- Checking the NIN against the national database needs a licensed provider. Until one is plugged in
  (see NinVerifier below), staff review each submission and mark it verified or rejected.
"""

import base64
import binascii
import hashlib
import hmac
import io
import re
from dataclasses import dataclass
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from app.core.config import settings

MODEL_PATH = Path(__file__).resolve().parents[1] / "data" / "models" / "face_detection_yunet_2023mar.onnx"

MAX_PHOTO_BYTES = 4 * 1024 * 1024  # decoded upload limit
MIN_SIDE = 240  # pixels; smaller pictures are too poor to review
OUTPUT_SIDE = 384  # stored avatar size (square crop around the face)
MIN_FACE_FRACTION = 0.16  # face width as a share of the picture width
MIN_SHARPNESS = 25.0  # variance of the Laplacian inside the face box; lower means blurred


class IdentityError(ValueError):
    """A problem the farmer can fix. The message is safe to show."""


# ---------------------------------------------------------------- NIN

def normalize_nin(raw: str) -> str:
    digits = re.sub(r"[\s-]", "", raw or "")
    if not re.fullmatch(r"\d{11}", digits):
        raise IdentityError("A NIN has exactly 11 digits. Check the number on your NIN slip or card.")
    if len(set(digits)) == 1:
        raise IdentityError("That is not a valid NIN. Check the number on your NIN slip or card.")
    return digits


def _key_material(purpose: bytes) -> bytes:
    base = (settings.data_encryption_key or settings.secret_key).encode()
    return hashlib.sha256(purpose + b"|" + base).digest()


def _fernet() -> Fernet:
    if settings.data_encryption_key:
        try:
            return Fernet(settings.data_encryption_key.encode())
        except (ValueError, binascii.Error):
            pass  # not a Fernet key: derive one from the text instead
    return Fernet(base64.urlsafe_b64encode(_key_material(b"jagric-nin-encrypt")))


def hash_nin(nin: str) -> str:
    return hmac.new(_key_material(b"jagric-nin-hash"), nin.encode(), hashlib.sha256).hexdigest()


def encrypt_nin(nin: str) -> str:
    return _fernet().encrypt(nin.encode()).decode()


def decrypt_nin(token: str) -> str:
    try:
        return _fernet().decrypt(token.encode()).decode()
    except InvalidToken as error:
        raise IdentityError("The stored NIN cannot be read with the current encryption key.") from error


def mask_nin(last4: str) -> str:
    return "*******" + last4


# ---------------------------------------------------------------- Photo

@dataclass
class PhotoResult:
    jpeg: bytes
    face_score: float


def decode_data_url(value: str) -> bytes:
    """Accept 'data:image/jpeg;base64,....' or bare base64 and return the raw bytes."""
    if not value:
        raise IdentityError("Add a photo of your face.")
    payload = value.split(",", 1)[1] if value.startswith("data:") else value
    if len(payload) > MAX_PHOTO_BYTES * 4 // 3 + 16:
        raise IdentityError("That photo is too large. Take it again or choose a smaller one.")
    try:
        return base64.b64decode(payload, validate=False)
    except (binascii.Error, ValueError) as error:
        raise IdentityError("The photo could not be read. Please take it again.") from error


_detector = None


def _get_detector():
    global _detector
    if _detector is None:
        import cv2

        _detector = cv2.FaceDetectorYN.create(str(MODEL_PATH), "", (320, 320), 0.8, 0.3, 50)
    return _detector


def check_face_photo(raw: bytes) -> PhotoResult:
    """Confirm the picture shows one clear human face, then return a small square JPEG of it."""
    import cv2
    import numpy as np
    from PIL import Image, ImageOps, UnidentifiedImageError

    if len(raw) > MAX_PHOTO_BYTES:
        raise IdentityError("That photo is too large. Take it again or choose a smaller one.")
    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        picture = Image.open(io.BytesIO(raw))
        picture.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise IdentityError("That file is not a photo we can read. Use a JPG or PNG picture.") from error
    picture = ImageOps.exif_transpose(picture).convert("RGB")  # also straightens phone photos
    width, height = picture.size
    if min(width, height) < MIN_SIDE:
        raise IdentityError("The photo is too small. Take it closer, in good light.")

    scale = 960 / max(width, height)
    if scale < 1:
        picture = picture.resize((round(width * scale), round(height * scale)), Image.LANCZOS)
        width, height = picture.size
    bgr = cv2.cvtColor(np.asarray(picture), cv2.COLOR_RGB2BGR)

    detector = _get_detector()
    detector.setInputSize((width, height))
    _, faces = detector.detect(bgr)
    faces = [] if faces is None else list(faces)
    if not faces:
        raise IdentityError("We could not see a face. Look at the camera in good light, with nothing covering your face.")
    if len(faces) > 1:
        raise IdentityError("More than one face is in the photo. Take a photo of yourself alone.")

    x, y, w, h = faces[0][0:4]
    score = float(faces[0][14])
    if w < MIN_FACE_FRACTION * width:
        raise IdentityError("Your face is too small in the photo. Hold the phone closer.")
    if x < -0.05 * w or y < -0.05 * h or x + w > width * 1.02 or y + h > height * 1.02:
        raise IdentityError("Your whole face must fit inside the photo.")

    # Roughly front-facing: the nose sits between the eyes and the eyes are level.
    right_eye, left_eye, nose = faces[0][4:6], faces[0][6:8], faces[0][8:10]
    eye_gap = abs(left_eye[0] - right_eye[0])
    if eye_gap < 1 or not (min(left_eye[0], right_eye[0]) < nose[0] < max(left_eye[0], right_eye[0])):
        raise IdentityError("Face the camera straight on, not to the side.")
    tilt = abs(left_eye[1] - right_eye[1]) / eye_gap
    if tilt > 0.45:
        raise IdentityError("Hold the phone upright and level, and look straight at the camera.")

    x0, y0 = max(int(x), 0), max(int(y), 0)
    face_region = cv2.cvtColor(bgr[y0 : int(y + h), x0 : int(x + w)], cv2.COLOR_BGR2GRAY)
    if face_region.size == 0 or cv2.Laplacian(face_region, cv2.CV_64F).var() < MIN_SHARPNESS:
        raise IdentityError("The photo is blurred. Hold still and take it again in good light.")

    # Square crop with room around the face, so every avatar looks the same.
    cx, cy = x + w / 2, y + h / 2
    half = min(max(w, h) * 1.15, width / 2, height / 2)  # never larger than the picture itself
    cx = min(max(cx, half), width - half)  # slide the square inside the picture instead of padding with black
    cy = min(max(cy, half), height - half)
    box = (round(cx - half), round(cy - half), round(cx + half), round(cy + half))
    cropped = picture.crop(box).resize((OUTPUT_SIDE, OUTPUT_SIDE), Image.LANCZOS)
    out = io.BytesIO()
    cropped.save(out, format="JPEG", quality=86, optimize=True)  # re-encoding drops EXIF and location data
    return PhotoResult(jpeg=out.getvalue(), face_score=round(score, 3))


# ---------------------------------------------------------------- Verification

@dataclass
class VerificationOutcome:
    status: str  # "pending" | "verified" | "rejected"
    method: str
    note: str | None = None


class NinVerifier:
    """Plug-in point for a licensed NIN verification provider (for example Dojah, Smile ID, Youverify or Prembly).

    A provider adapter receives the NIN and the face photo, calls the provider with its own API key,
    and returns "verified" or "rejected". Add it to ``get_nin_verifier`` and set ``NIN_VERIFIER``.
    The default hands the case to staff, who check it themselves.
    """

    name = "manual"

    def verify(self, nin: str, photo_jpeg: bytes) -> VerificationOutcome:
        return VerificationOutcome(status="pending", method="manual")


def get_nin_verifier() -> NinVerifier:
    return NinVerifier()
