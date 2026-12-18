from io import BytesIO
from pathlib import Path

from pypdf import PdfReader
from ai_assistant.models import PolicyDocument

MAX_POLICY_SIZE = 5 * 1024 * 1024  # 5 MB


def get_active_policy_context():
    policies = PolicyDocument.objects.filter(is_active=True).exclude(extracted_text="")

    if not policies.exists():
        return ""

    policy_context = []

    for policy in policies:
        policy_context.append(
            f"Policy Title: {policy.title}\n"
            f"Policy Content:\n{policy.extracted_text}"
        )

    return "\n\n".join(policy_context)


class PolicyExtractionError(Exception):
    pass


def extract_policy_text(file_obj):
    """
    Extract readable text from PDF or TXT policy files.
    Accepts a Django UploadedFile or FieldFile.
    """
    try:
        file_obj.seek(0)
        raw_data = file_obj.read()

        if not raw_data:
            raise PolicyExtractionError("The uploaded file is empty.")

        if len(raw_data) > MAX_POLICY_SIZE:
            raise PolicyExtractionError("File size must not exceed 5 MB.")

        extension = Path(file_obj.name).suffix.lower()

        if extension == ".txt":
            try:
                content = raw_data.decode("utf-8-sig")
            except UnicodeDecodeError as exc:
                raise PolicyExtractionError(
                    "TXT file must use UTF-8 encoding."
                ) from exc

        elif extension == ".pdf":
            try:
                reader = PdfReader(BytesIO(raw_data))

                if reader.is_encrypted:
                    raise PolicyExtractionError(
                        "Password-protected PDFs are not supported."
                    )

                content = "\n".join(page.extract_text() or "" for page in reader.pages)

            except PolicyExtractionError:
                raise
            except Exception as exc:
                raise PolicyExtractionError("Unable to read this PDF file.") from exc

        else:
            raise PolicyExtractionError("Only PDF and TXT files are supported.")

        content = content.strip()

        if not content:
            raise PolicyExtractionError("No readable text found in the uploaded file.")

        return content

    except PolicyExtractionError:
        raise
    except Exception as exc:
        raise PolicyExtractionError("Unable to extract policy text.") from exc
