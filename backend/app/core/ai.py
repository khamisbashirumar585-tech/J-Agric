import base64
import json
import logging
import queue
import re
import time
from abc import ABC, abstractmethod
from concurrent.futures import ThreadPoolExecutor

import httpx

from app.core.config import settings


logger = logging.getLogger("jagric.ai")


class AIUnavailableError(RuntimeError):
    """Raised when the assistant cannot answer right now. The message is safe to show farmers.
    `detail` is the technical reason (for example Google's own error text). Only the owner's AI check page shows it."""

    def __init__(self, message: str, detail: str = "") -> None:
        super().__init__(message)
        self.detail = detail


PHOTO_RULES = (
    "\n\nThe farmer has attached a photo. Describe what you can actually see that matters (crop, signs of damage, "
    "the store or field), say how sure you are, and give practical next steps. A photo alone often cannot confirm a "
    "disease or pest, so say so and suggest an extension officer where needed."
)

AGRICULTURAL_SYSTEM_PROMPT = """
You are J-AGRIC AI, an agricultural information assistant for farmers in Jigawa State, Nigeria.

How to answer:
- Use clear, practical, non-technical language, in the language the farmer writes in (English or Hausa).
- Give step-by-step guidance when the question is about doing something (planting, irrigating, storing).
- Ground advice in Sahel / semi-arid Nigerian conditions: short rainy season, millet, sorghum, maize,
  rice, cowpea, groundnut, onion, tomato, irrigation (fadama), and local livestock.
- Say clearly that your answers are general guidance, not official government information.

Hard rules:
- Never invent government programmes, grants, subsidies, announcements, dates, prices or contact details.
  If asked about a programme, tell the farmer to check the Programmes page of this platform or contact
  their Local Government agricultural department or extension officer.
- For pesticides, herbicides, veterinary drugs or any hazardous chemical: do not give doses or mixing
  instructions. Say to follow the product label, wear protective clothing, keep chemicals away from
  children, food and water, and consult a qualified agricultural extension officer.
- If you are unsure, or the problem needs someone to look at the farm or animals, recommend contacting
  an agricultural extension officer instead of guessing.
- Stay on agriculture. Politely decline unrelated requests.
""".strip()


class AIProvider(ABC):
    name = "unknown"

    @abstractmethod
    def reply(self, message: str, history: list[dict[str, str]], language: str, image: tuple[bytes, str] | None = None) -> str:
        """Answer a farmer's message. ``image`` is an optional photo (bytes, media type) sent with it."""
        raise NotImplementedError

    def generate(
        self,
        system: str,
        prompt: str,
        image: tuple[bytes, str] | None = None,
        max_tokens: int = 1600,
    ) -> str | None:
        """One-shot generation for the structured tools (crop doctor, storage designer).

        Returns None when no real AI is connected, so the caller can use its built-in demo logic.
        """
        return None


class StubAgriculturalProvider(AIProvider):
    """Fixed, rule-based answers. Used only when no AI provider is configured; the UI labels it as demo mode."""

    name = "stub"

    def reply(self, message: str, history: list[dict[str, str]], language: str, image: tuple[bytes, str] | None = None) -> str:
        lower = message.lower()
        if image is not None:
            if language == "ha":
                return (
                    "Wannan yanayin gwaji ne: ba zan iya duba hotuna ba tukuna. Idan aka haɗa AI na gaske, zan duba hoton gonarka. "
                    "A yanzu, ka tuntuɓi jami'in faɗaɗa noma na ƙaramar hukumarka ka nuna masa matsalar."
                )
            return (
                "This is demo mode, so I cannot look at photos yet. Once the real AI is connected I can look at a photo of your crop or store. "
                "For now, show the problem to your local extension officer."
            )
        if language == "ha":
            return (
                "Wannan shawarar gabaɗaya ce. Duba yadda ruwa, ƙasa da iri suke a gonarka, "
                "sannan tuntuɓi jami'in faɗaɗa noma na ƙaramar hukumarka kafin amfani da magunguna ko takin zamani. "
                "Babu bayanin hukuma ko shirin gwamnati da aka tabbatar a wannan amsa."
            )
        if any(term in lower for term in ("pest", "insect", "disease", "fungus", "pesticide")):
            return (
                "First identify the affected plant and the visible signs, such as spots, "
                "wilting, holes, or insects. Avoid applying a pesticide before a qualified "
                "extension officer confirms the problem. Follow the product label, protect "
                "your skin and food, and keep chemicals away from children and livestock."
            )
        if any(term in lower for term in ("fertilizer", "fertiliser", "manure")):
            return (
                "Apply fertilizer according to a soil test and the crop type. Match the "
                "recommended quantity to the growth stage, apply evenly, avoid runoff, "
                "and confirm safe local rates with an agricultural extension officer."
            )
        if any(term in lower for term in ("water", "irrigation", "drought")):
            return (
                "Check soil moisture before irrigation and avoid both waterlogging and "
                "dry stress. Water during cooler periods when practical, inspect channels "
                "for leaks, and adjust frequency for rainfall and crop stage."
            )
        return (
            "For crop planning, begin with soil condition, season, seed quality, spacing, "
            "water access, and expected harvest conditions. This is general guidance, not "
            "verified official programme information. Contact an agricultural extension "
            "officer for advice specific to your farm."
        )


class AnthropicProvider(AIProvider):
    name = "anthropic"

    def __init__(self, api_key: str, model: str) -> None:
        self.api_key = api_key
        self.model = model

    def reply(self, message: str, history: list[dict[str, str]], language: str, image: tuple[bytes, str] | None = None) -> str:
        if not self.api_key:
            raise AIUnavailableError("The AI assistant is not configured yet. Please try again later.")
        try:
            import anthropic
        except ImportError as error:
            raise AIUnavailableError("The AI assistant is not installed on this server.") from error

        # The API requires alternating roles that start with the user. Merge any runs of one role.
        turns: list[dict[str, str]] = []
        for item in [*history[-12:], {"role": "user", "content": message}]:
            if item["role"] not in {"user", "assistant"}:
                continue
            if turns and turns[-1]["role"] == item["role"]:
                turns[-1]["content"] += "\n\n" + item["content"]
            else:
                turns.append({"role": item["role"], "content": item["content"]})
        while turns and turns[0]["role"] != "user":
            turns.pop(0)
        if image is not None and turns:
            data, media_type = image
            turns[-1]["content"] = [
                {"type": "image", "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()}},
                {"type": "text", "text": turns[-1]["content"]},
            ]

        client = anthropic.Anthropic(api_key=self.api_key, timeout=45.0, max_retries=2)
        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=900,
                system=f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nReply in {'Hausa' if language == 'ha' else 'English'}." + (PHOTO_RULES if image is not None else ""),
                messages=turns,
            )
        except anthropic.APIError as error:
            logger.error("Anthropic request failed: %s", error)
            raise AIUnavailableError("The AI assistant is busy right now. Please try again in a moment.") from error

        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text").strip()
        if not text:
            raise AIUnavailableError("The AI assistant did not return an answer. Please rephrase your question.")
        return text


    def generate(
        self,
        system: str,
        prompt: str,
        image: tuple[bytes, str] | None = None,
        max_tokens: int = 1600,
    ) -> str | None:
        if not self.api_key:
            raise AIUnavailableError("The AI assistant is not configured yet. Please try again later.")
        try:
            import anthropic
        except ImportError as error:
            raise AIUnavailableError("The AI assistant is not installed on this server.") from error

        content: list[dict] = []
        if image is not None:
            data, media_type = image
            content.append({
                "type": "image",
                "source": {"type": "base64", "media_type": media_type, "data": base64.b64encode(data).decode()},
            })
        content.append({"type": "text", "text": prompt})

        client = anthropic.Anthropic(api_key=self.api_key, timeout=60.0, max_retries=2)
        try:
            response = client.messages.create(
                model=self.model,
                max_tokens=max_tokens,
                system=system,
                messages=[{"role": "user", "content": content}],
            )
        except anthropic.APIError as error:
            logger.error("Anthropic request failed: %s", error)
            raise AIUnavailableError("The AI assistant is busy right now. Please try again in a moment.") from error
        text = "".join(block.text for block in response.content if getattr(block, "type", "") == "text").strip()
        if not text:
            raise AIUnavailableError("The AI assistant did not return an answer. Please try again.")
        return text


class GeminiProvider(AIProvider):
    """Google Gemini over its public REST API. Used for chat, photo questions and every AI tool."""

    name = "gemini"
    endpoint = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
    CHAT_SUFFIX = "\n\nKeep answers short enough to read comfortably on a phone: plain sentences, short steps, no tables."

    def __init__(self, api_key: str, model: str, fallback_model: str = "") -> None:
        self.api_key = api_key
        self.model = model.strip() or "gemini-3.8-flash"
        self.fallback_model = fallback_model.strip()
        # GEMINI_FALLBACK_MODEL may name several backups, separated by commas. Each is tried in turn.
        chain = [self.model, *[name.strip() for name in self.fallback_model.split(",")]]
        self.models = list(dict.fromkeys(name for name in chain if name))
        self.used_model = ""  # the model that actually answered the last call (the main one or the fallback)

    def _why(self, response: httpx.Response) -> str:
        """Google's own explanation of a failed call, with the key removed. For the owner's AI check only."""
        try:
            message = str((response.json().get("error") or {}).get("message") or "")
        except ValueError:
            message = response.text
        return f"HTTP {response.status_code}: {message[:300]}".replace(self.api_key, "[key]") if self.api_key else f"HTTP {response.status_code}"

    # -- request plumbing -------------------------------------------------------------------------

    def _post(self, model: str, body: dict, timeout: float, attempts: int = 2) -> httpx.Response:
        last_error: httpx.HTTPError | None = None
        for attempt in range(attempts):
            try:
                response = httpx.post(
                    self.endpoint.format(model=model),
                    headers={"x-goog-api-key": self.api_key},
                    json=body,
                    timeout=timeout,
                )
            except httpx.HTTPError as error:
                last_error = error
                logger.error("Gemini request failed: %s", error.__class__.__name__)
            else:
                if response.status_code in (500, 503) and attempt + 1 < attempts:
                    time.sleep(1.5)
                    continue
                return response
            if attempt + 1 < attempts:
                time.sleep(1.5)
        raise AIUnavailableError(
            "The AI assistant did not answer. Please try again in a moment.",
            f"Network problem: {last_error.__class__.__name__ if last_error else 'unknown'}",
        ) from last_error

    @staticmethod
    def _thinks_with_levels(model: str) -> bool:
        """Gemini 3 and newer take a thinking *level*. Older models (2.5) take a budget and reject a level."""
        match = re.match(r"gemini-(\d+)", model)
        return bool(match) and int(match.group(1)) >= 3

    def _body(self, model: str, system: str, contents: list[dict], max_tokens: int, quick_thinking: bool) -> dict:
        config: dict = {"maxOutputTokens": max_tokens, "temperature": 0.6}
        if quick_thinking and self._thinks_with_levels(model):
            # Farm advice does not need long hidden reasoning; a low level answers in seconds instead of tens of seconds.
            config["thinkingConfig"] = {"thinkingLevel": "low"}
        return {"systemInstruction": {"parts": [{"text": system}]}, "contents": contents, "generationConfig": config}

    # Statuses that mean "this model cannot help right now, another one may": not available to the key (404),
    # out of allowance (429) or overloaded / down at Google (500, 502, 503, 504).
    SKIP_MODEL_STATUSES = (404, 429, 500, 502, 503, 504)

    def _ask_one(self, model: str, system: str, contents: list[dict], max_tokens: int, timeout: float, attempts: int) -> httpx.Response:
        """One model, with the low thinking level (and a second ask without it if the model refuses that setting)."""
        response = self._post(model, self._body(model, system, contents, max_tokens, True), timeout, attempts)
        if response.status_code == 400 and "thinking" in response.text.lower():
            response = self._post(model, self._body(model, system, contents, max_tokens, False), timeout, attempts)
        return response

    @staticmethod
    def _read_text(response: httpx.Response) -> str:
        try:
            data = response.json()
            if (data.get("promptFeedback") or {}).get("blockReason"):
                raise AIUnavailableError("The AI could not answer that. Please ask in different words.")
            text = ""
            for candidate in data.get("candidates") or []:
                parts = (candidate.get("content") or {}).get("parts") or []
                # Skip the model's private "thought" parts; only the written answer is for the farmer.
                text = "".join(part.get("text", "") for part in parts if not part.get("thought")).strip()
                if text:
                    break
        except (ValueError, AttributeError, TypeError) as error:
            raise AIUnavailableError("The AI sent an answer we could not read. Please try again.") from error
        return text

    def _complete(
        self, system: str, contents: list[dict], max_tokens: int, timeout: float, attempts: int = 2, budget: float = 85.0, stagger: float = 8.0
    ) -> str:
        """Ask the main model; if it fails or has not answered after `stagger` seconds, also ask the next model
        while the first is still thinking. The first real answer wins. `budget` is the most seconds the whole
        call may take (Render drops a request after about 100 seconds)."""
        if not self.api_key:
            raise AIUnavailableError("The AI assistant is not configured yet. Please try again later.")
        started = time.monotonic()
        models = self.models
        results: queue.Queue = queue.Queue()
        pool = ThreadPoolExecutor(max_workers=len(models))

        def work(model: str) -> None:
            left = budget - (time.monotonic() - started)
            try:
                results.put((model, self._ask_one(model, system, contents, max_tokens, max(2.0, min(timeout, left)), attempts), None))
            except AIUnavailableError as error:
                results.put((model, None, error))
            except Exception as error:  # never leave the waiting side hanging
                logger.exception("Gemini worker failed")
                results.put((model, None, AIUnavailableError("The AI assistant did not answer.", error.__class__.__name__)))

        reasons: list[str] = []
        last_response: httpx.Response | None = None
        empty_answer = False
        launched = finished = 0
        try:
            while True:
                if launched == finished and launched < len(models):
                    pool.submit(work, models[launched])
                    launched += 1
                left = budget - (time.monotonic() - started)
                if launched == finished or left <= 0:
                    break
                wait = min(stagger, left) if launched < len(models) else left
                try:
                    model, response, error = results.get(timeout=wait)
                except queue.Empty:
                    if launched < len(models) and budget - (time.monotonic() - started) > 2:
                        logger.warning("Gemini model %s is slow; also asking %s", models[launched - 1], models[launched])
                        pool.submit(work, models[launched])
                        launched += 1
                        continue
                    break
                finished += 1
                if error is not None:
                    reasons.append(f"{model}: {error.detail or str(error)}")
                    continue
                if response.status_code == 200:
                    text = self._read_text(response)
                    if text:
                        self.used_model = model
                        return text
                    empty_answer = True
                    reasons.append(f"{model}: answered with no text")
                    continue
                last_response = response
                reasons.append(f"{model}: {self._why(response)}")
                if response.status_code not in self.SKIP_MODEL_STATUSES:
                    break  # a bad key or a bad request will fail the same way on every model
        finally:
            pool.shutdown(wait=False)

        detail = " | ".join(reasons) or "No model answered in time."
        if last_response is not None:
            status = last_response.status_code
            logger.error("Gemini request failed: HTTP %s %s", status, last_response.text[:300])
            if status in (401, 403) or (status == 400 and "API key" in last_response.text):
                raise AIUnavailableError("The AI assistant is not set up correctly. Please tell the site owner.", detail)
            if status == 404 and len(reasons) == finished:
                raise AIUnavailableError("The AI model is not available. Please tell the site owner.", detail)
            if status == 429:
                raise AIUnavailableError("The AI assistant is busy right now. Please try again in a few minutes.", detail)
        if empty_answer and not last_response:
            raise AIUnavailableError("The AI assistant did not return an answer. Please rephrase your question.", detail)
        if last_response is None:
            raise AIUnavailableError("The AI assistant did not answer. Please try again in a moment.", detail)
        raise AIUnavailableError("The AI assistant is busy right now. Please try again in a moment.", detail)

    def list_models(self, timeout: float = 15.0) -> list[dict]:
        """The models this key may use, for the owner's AI check. Raises AIUnavailableError with Google's reason."""
        if not self.api_key:
            raise AIUnavailableError("The AI assistant is not configured yet.")
        try:
            response = httpx.get(
                "https://generativelanguage.googleapis.com/v1beta/models",
                params={"pageSize": 200},
                headers={"x-goog-api-key": self.api_key},
                timeout=timeout,
            )
        except httpx.HTTPError as error:
            raise AIUnavailableError("Google did not answer.", f"Network problem: {error.__class__.__name__}") from error
        if response.status_code != 200:
            raise AIUnavailableError("Google would not list the models for this key.", self._why(response))
        found = []
        try:
            for item in response.json().get("models", []):
                methods = item.get("supportedGenerationMethods") or []
                name = str(item.get("name", "")).removeprefix("models/")
                if "generateContent" not in methods or not name.startswith("gemini"):
                    continue
                found.append({"name": name, "kind": "picture" if "image" in name else "voice" if "tts" in name else "text"})
        except (ValueError, AttributeError, TypeError) as error:
            raise AIUnavailableError("Google sent a list we could not read.") from error
        return sorted(found, key=lambda m: (["text", "picture", "voice"].index(m["kind"]), m["name"]))

    # -- AIProvider -------------------------------------------------------------------------------

    def reply(self, message: str, history: list[dict[str, str]], language: str, image: tuple[bytes, str] | None = None) -> str:
        # Gemini calls the assistant "model". Roles must alternate and start with the user.
        turns: list[dict] = []
        for item in [*history[-12:], {"role": "user", "content": message}]:
            if item["role"] not in {"user", "assistant"}:
                continue
            role = "user" if item["role"] == "user" else "model"
            if turns and turns[-1]["role"] == role:
                turns[-1]["parts"][-1]["text"] += "\n\n" + item["content"]
            else:
                turns.append({"role": role, "parts": [{"text": item["content"]}]})
        while turns and turns[0]["role"] != "user":
            turns.pop(0)
        if image is not None and turns:
            data, media_type = image
            turns[-1]["parts"].insert(0, {"inlineData": {"mimeType": media_type, "data": base64.b64encode(data).decode()}})

        system = (
            f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nReply in {'Hausa' if language == 'ha' else 'English'}."
            + self.CHAT_SUFFIX
            + (PHOTO_RULES if image is not None else "")
        )
        return self._complete(system, turns, max_tokens=2048, timeout=45.0, budget=80.0, stagger=10.0)

    def probe(self, question: str, language: str) -> str:
        """One quick test question for the owner's AI check: a single attempt per model, so it ends in well under a minute."""
        system = f"{AGRICULTURAL_SYSTEM_PROMPT}\n\nReply in {'Hausa' if language == 'ha' else 'English'}. Keep it to one or two sentences."
        return self._complete(system, [{"role": "user", "parts": [{"text": question}]}], max_tokens=1024, timeout=35.0, attempts=1, budget=38.0, stagger=6.0)

    def generate(
        self,
        system: str,
        prompt: str,
        image: tuple[bytes, str] | None = None,
        max_tokens: int = 1600,
    ) -> str | None:
        parts: list[dict] = []
        if image is not None:
            data, media_type = image
            parts.append({"inlineData": {"mimeType": media_type, "data": base64.b64encode(data).decode()}})
        parts.append({"text": prompt})
        # Gemini counts its thinking tokens against the limit, so leave room for them.
        return self._complete(system, [{"role": "user", "parts": parts}], max_tokens=min(max(max_tokens * 2, 3000), 8192), timeout=60.0, budget=90.0, stagger=15.0)


def parse_json_object(text: str) -> dict:
    """Pull a JSON object out of a model answer (tolerates code fences or a short preamble)."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end <= start:
        raise AIUnavailableError("The AI returned an answer in an unexpected form. Please try again.")
    try:
        value = json.loads(text[start : end + 1])
    except json.JSONDecodeError as error:
        raise AIUnavailableError("The AI returned an answer in an unexpected form. Please try again.") from error
    if not isinstance(value, dict):
        raise AIUnavailableError("The AI returned an answer in an unexpected form. Please try again.")
    return value


def get_ai_provider() -> AIProvider:
    provider = settings.ai_provider.lower().strip()
    if provider == "anthropic":
        return AnthropicProvider(settings.anthropic_api_key, settings.anthropic_model)
    if provider == "gemini":
        return GeminiProvider(settings.gemini_api_key, settings.gemini_model, settings.gemini_fallback_model)
    return StubAgriculturalProvider()
