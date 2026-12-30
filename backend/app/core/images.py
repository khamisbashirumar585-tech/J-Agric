"""AI picture generation (storage designs) and safe handling of photos sent to the assistant.

Pictures are made by an outside image service. Without a key nothing is generated and the app says so;
it never shows a stock picture or a drawing as if the AI had made it.
"""

import base64
import io
import logging
import time
from abc import ABC, abstractmethod

import httpx

from app.core.config import settings


logger = logging.getLogger("jagric.images")


class ImageUnavailableError(RuntimeError):
    """The picture could not be made. The message is safe to show farmers. `detail` is the technical reason, for the owner's AI check only."""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


class ImageProvider(ABC):
    name = "unknown"
    model = ""

    @abstractmethod
    def generate(self, prompt: str, timeout: float = 90.0) -> tuple[bytes, str]:
        """Return (image bytes, content type). Keep `timeout` under the host's own limit (about 100 seconds on Render)."""
        raise NotImplementedError


def _why(response: httpx.Response, api_key: str) -> str:
    try:
        error = response.json().get("error") or {}
        message = str(error.get("message") if isinstance(error, dict) else error)
    except (ValueError, AttributeError):
        message = response.text
    text = f"HTTP {response.status_code}: {message[:300]}"
    return text.replace(api_key, "[key]") if api_key else text


def _fail(provider: str, response: httpx.Response, api_key: str = "") -> ImageUnavailableError:
    logger.error("%s image request failed: HTTP %s %s", provider, response.status_code, response.text[:300])
    why = _why(response, api_key)
    if response.status_code in (400, 422):
        return ImageUnavailableError("The image service could not make a picture for this design. Please try again later.", why)
    if response.status_code in (401, 403):
        return ImageUnavailableError("The image service is not set up correctly. Please tell the site owner.", why)
    if response.status_code == 429:
        return ImageUnavailableError("The image service is busy or out of credit. Please try again later.", why)
    return ImageUnavailableError("The image service is not available right now. Please try again in a moment.", why)


class OpenAIImageProvider(ImageProvider):
    name = "openai"

    def __init__(self, api_key: str, model: str, quality: str) -> None:
        self.api_key = api_key
        self.model = model or "gpt-image-1"
        self.quality = quality

    def generate(self, prompt: str, timeout: float = 90.0) -> tuple[bytes, str]:
        body: dict = {"model": self.model, "prompt": prompt, "size": "1024x1024", "n": 1}
        if self.model.startswith("dall-e"):
            body["response_format"] = "b64_json"
        else:
            body.update({"quality": self.quality, "output_format": "jpeg", "output_compression": 82})
        try:
            response = httpx.post(
                "https://api.openai.com/v1/images/generations",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=body,
                timeout=timeout,
            )
        except httpx.HTTPError as error:
            logger.error("OpenAI image request failed: %s", error)
            raise ImageUnavailableError("The image service did not answer. Please try again in a moment.", f"Network problem: {error.__class__.__name__}") from error
        if response.status_code != 200:
            raise _fail("OpenAI", response, self.api_key)
        try:
            encoded = response.json()["data"][0]["b64_json"]
            return base64.b64decode(encoded), "image/jpeg" if not self.model.startswith("dall-e") else "image/png"
        except (KeyError, IndexError, ValueError, TypeError) as error:
            raise ImageUnavailableError("The image service sent an answer we could not read. Please try again.") from error


class GeminiImageProvider(ImageProvider):
    name = "gemini"
    # Used when IMAGE_MODEL is empty: the newest first, then cheaper or older ones. An owner-chosen IMAGE_MODEL is used alone.
    DEFAULT_MODELS = ("gemini-3.1-flash-image", "gemini-3.1-flash-lite-image", "gemini-2.5-flash-image")

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.models = [model.strip()] if model.strip() else list(self.DEFAULT_MODELS)
        self.model = self.models[0]  # becomes the model that actually made the picture

    def _one(self, model: str, prompt: str, timeout: float) -> tuple[bytes, str]:
        try:
            response = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": self.api_key},
                json={
                    "contents": [{"parts": [{"text": prompt}]}],
                    "generationConfig": {"responseModalities": ["TEXT", "IMAGE"]},
                },
                timeout=timeout,
            )
        except httpx.HTTPError as error:
            logger.error("Gemini image request failed: %s", error)
            raise ImageUnavailableError("The image service did not answer. Please try again in a moment.", f"Network problem: {error.__class__.__name__}") from error
        if response.status_code != 200:
            raise _fail("Gemini", response, self.api_key)
        try:
            for candidate in response.json().get("candidates", []):
                for part in candidate.get("content", {}).get("parts", []):
                    inline = part.get("inlineData") or part.get("inline_data")
                    if inline and inline.get("data"):
                        return base64.b64decode(inline["data"]), inline.get("mimeType") or inline.get("mime_type") or "image/png"
        except (ValueError, TypeError, AttributeError) as error:
            raise ImageUnavailableError("The image service sent an answer we could not read. Please try again.") from error
        raise ImageUnavailableError("The image service did not return a picture for this design. Please try again.", "The service answered but sent no picture (it may have refused the request).")

    def generate(self, prompt: str, timeout: float = 90.0) -> tuple[bytes, str]:
        started = time.monotonic()
        problems: list[str] = []
        last: ImageUnavailableError | None = None
        for index, model in enumerate(self.models):
            left = timeout - (time.monotonic() - started)
            if left < 5:
                break
            try:
                result = self._one(model, prompt, left)
            except ImageUnavailableError as error:
                last = error
                problems.append(f"{model}: {error.detail or str(error)}")
                # Another picture model may be open to this key when this one is missing (404), refused (400) or out of quota (429).
                retryable = any(code in error.detail for code in ("HTTP 404", "HTTP 429", "HTTP 400"))
                if retryable and index + 1 < len(self.models):
                    logger.warning("Gemini picture model %s failed (%s); trying %s", model, error.detail[:80], self.models[index + 1])
                    continue
                if len(problems) > 1:
                    error.detail = " | ".join(problems)
                raise
            self.model = model
            return result
        if last is not None:
            last.detail = " | ".join(problems)
            raise last
        raise ImageUnavailableError("The image service did not answer in time. Please try again.", "No time left to try a picture model.")


def get_image_provider() -> ImageProvider | None:
    name = settings.image_provider.lower().strip()
    if name == "openai" and settings.openai_api_key:
        return OpenAIImageProvider(settings.openai_api_key, settings.image_model, settings.image_quality)
    if name == "gemini" and settings.gemini_api_key:
        return GeminiImageProvider(settings.gemini_api_key, settings.image_model)
    return None


def storage_prompt(crop_name: str, quantity_kg: int, design: dict, materials: list[str], power: str) -> str:
    """Build the picture request from the app's own calculated design, not from free text typed by the user."""
    dimensions = ", ".join(f"{key.replace('_', ' ')} {value}" for key, value in list(design["dimensions"].items())[:6])
    parts = "; ".join(design["components"][:4])
    built_with = ", ".join(materials[:6]) if materials else "mud brick, cement blocks, timber and corrugated metal"
    energy = {"solar": " with a small solar panel on the roof", "grid": " with a mains power connection", "none": ""}.get(power, "")
    return (
        f"A realistic, clear architectural visualisation of a {design['title'].lower()} for storing "
        f"{quantity_kg:,} kg of {crop_name.lower()} on a smallholder farm in Jigawa State, northern Nigeria: "
        f"flat sandy Sahel landscape, a few neem trees, bright daylight. Size: {dimensions}. "
        f"Main parts: {parts}. Built with {built_with}{energy}. "
        "Show the whole structure from a three-quarter view so its shape, raised floor, roof, vents and doors are "
        "easy to see. No people, no text, no labels, no logos, no watermark."
    )[:1800]


# ---------------------------------------------------------------- photos sent to the assistant

MAX_CHAT_PHOTO_BYTES = 6 * 1024 * 1024


def prepare_chat_photo(value: str) -> tuple[bytes, str]:
    """Decode a photo from the chat, check it is really a picture, and return a small JPEG of it."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    payload = value.split(",", 1)[1] if value.startswith("data:") else value
    try:
        raw = base64.b64decode(payload, validate=False)
    except ValueError as error:
        raise ValueError("The photo could not be read. Please take it again.") from error
    if not raw or len(raw) > MAX_CHAT_PHOTO_BYTES:
        raise ValueError("That photo is too large. Take it again or choose a smaller one.")
    return shrink_photo(raw)


def shrink_photo(raw: bytes) -> tuple[bytes, str]:
    """Check bytes are really a picture and return a small JPEG of it, without EXIF or location data."""
    from PIL import Image, ImageOps, UnidentifiedImageError

    Image.MAX_IMAGE_PIXELS = 40_000_000
    try:
        picture = Image.open(io.BytesIO(raw))
        picture.load()
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as error:
        raise ValueError("That file is not a photo we can read. Use a JPG or PNG picture.") from error
    picture = ImageOps.exif_transpose(picture).convert("RGB")
    picture.thumbnail((1280, 1280))
    out = io.BytesIO()
    picture.save(out, format="JPEG", quality=84, optimize=True)  # also drops EXIF and location data
    return out.getvalue(), "image/jpeg"
