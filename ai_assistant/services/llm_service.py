from django.conf import settings
from google import genai


class GeminiServiceError(Exception):
    """Raised when Gemini service fails."""

    pass


class GeminiService:

    def __init__(self):
        api_key = settings.GEMINI_API_KEY

        if not api_key:
            raise GeminiServiceError("Gemini API key is not configured.")

        self.client = genai.Client(api_key=api_key)
        self.model = settings.GEMINI_MODEL

    def generate_response(self, prompt: str) -> str:
        prompt = prompt.strip()

        if not prompt:
            raise ValueError("Prompt cannot be empty.")

        try:
            response = self.client.models.generate_content(
                model=self.model,
                contents=prompt,
            )

            answer = response.text

            if not answer:
                raise GeminiServiceError("Gemini returned an empty response.")

            return answer.strip()

        except GeminiServiceError:
            raise

        except Exception as exc:
            raise GeminiServiceError("Unable to generate AI response.") from exc
