import os
from dotenv import load_dotenv

load_dotenv()

SESSION_COOKIE      = os.getenv("MOSTAQL_SESSION_COOKIE", "")
XSRF_TOKEN     = os.getenv("MOSTAQL_XSRF_TOKEN", "")
GEMINI_API_KEY      = os.getenv("GEMINI_API_KEY", "")
GMAIL_ADDRESS       = os.getenv("GMAIL_ADDRESS", "")
GMAIL_APP_PASSWORD  = os.getenv("GMAIL_APP_PASSWORD", "")
NOTIFY_EMAIL        = os.getenv("NOTIFY_EMAIL", "")
MIN_SCORE           = int(os.getenv("MIN_SCORE", "7"))
POLL_INTERVAL_MINUTES = int(os.getenv("POLL_INTERVAL_MINUTES", "5"))


def validate():
    """Call once at startup to catch missing config early."""
    required = {
        "MOSTAQL_SESSION_COOKIE": SESSION_COOKIE,
        "GEMINI_API_KEY":         GEMINI_API_KEY,
        "GMAIL_ADDRESS":          GMAIL_ADDRESS,
        "GMAIL_APP_PASSWORD":     GMAIL_APP_PASSWORD,
        "NOTIFY_EMAIL":           NOTIFY_EMAIL,
    }
    missing = [k for k, v in required.items() if not v or "YOUR_" in v]
    if missing:
        raise ValueError(
            f"\n[CONFIG ERROR] The following .env variables are missing or still have placeholder values:\n"
            + "\n".join(f"  - {m}" for m in missing)
            + "\n\nCopy .env.example to .env and fill in each value."
        )
