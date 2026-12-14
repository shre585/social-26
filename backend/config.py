
import os
from pathlib import Path
from typing import List, Literal

# =====================================================
# PROJECT ROOT
# =====================================================

PROJECT_ROOT = Path(__file__).resolve().parent.parent


# =====================================================
# LOAD ENVIRONMENT VARIABLES
# =====================================================

try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    env_file = PROJECT_ROOT / ".env"

    if env_file.exists():
        with open(env_file, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()

                if line and not line.startswith("#") and "=" in line:
                    key, value = line.split("=", 1)
                    key = key.strip()
                    value = value.strip().strip('"').strip("'")

                    if key and key not in os.environ:
                        os.environ[key] = value


# =====================================================
# HELPER FUNCTIONS
# =====================================================

def get_int_env(name: str, default: int) -> int:
    """Read and validate integer environment variables."""

    try:
        value = int(os.getenv(name, str(default)))

        if value <= 0:
            raise ValueError

        return value

    except (ValueError, TypeError):
        return default


def get_path_env(name: str, default: str) -> Path:
    """Resolve storage paths safely."""

    value = (os.getenv(name) or default).strip() or default
    path = Path(value).expanduser()

    if not path.is_absolute():
        path = PROJECT_ROOT / path

    return path.resolve()


def get_cors_origins() -> List[str]:
    """Parse and normalize allowed CORS origins from environment."""
    env_mode = (os.getenv("ENVIRONMENT") or "development").strip().lower()
    if env_mode == "production":
        default_origins = "https://social-26-frontend-0c6c.onrender.com,https://social-26-frontend.onrender.com"
    else:
        default_origins = (
            "http://localhost:5173,http://127.0.0.1:5173,"
            "http://localhost:3000,http://127.0.0.1:3000,"
            "https://social-26-frontend-0c6c.onrender.com,https://social-26-frontend.onrender.com"
        )

    raw = os.getenv("CORS_ORIGINS") or default_origins
    origins: List[str] = []
    for item in raw.split(","):
        cleaned = item.strip()
        if not cleaned:
            continue
        if cleaned == "*" and env_mode == "production":
            continue
        origins.append(cleaned if cleaned == "*" else cleaned.rstrip("/"))
    return origins or [
        "https://social-26-frontend-0c6c.onrender.com",
        "https://social-26-frontend.onrender.com",
    ]


# =====================================================
# SETTINGS
# =====================================================

class Settings:

    ENVIRONMENT: str = (os.getenv("ENVIRONMENT") or "development").strip().lower()
    ALLOW_RUNTIME_KEY_MUTATION: bool = (
        os.getenv("ALLOW_RUNTIME_KEY_MUTATION", "false").strip().lower() in {"1", "true", "yes", "on"}
    )

    # -------------------------------------------------
    # STORAGE
    # -------------------------------------------------

    UPLOAD_DIR: Path = get_path_env("UPLOAD_DIR", "uploads")

    OUTPUT_DIR: Path = get_path_env("OUTPUT_DIR", "outputs")

    MAX_UPLOAD_MB: int = get_int_env("MAX_UPLOAD_MB", 1024)

    MAX_CONCURRENT_JOBS: int = get_int_env(
        "MAX_CONCURRENT_JOBS", 2
    )

    # -------------------------------------------------
    # FFMPEG CONFIGURATION
    # -------------------------------------------------

    FFMPEG_BIN: str = os.getenv("FFMPEG_BIN", "ffmpeg")

    FFPROBE_BIN: str = os.getenv("FFPROBE_BIN", "ffprobe")

    FFMPEG_THREADS: int = get_int_env("FFMPEG_THREADS", 2)

    # -------------------------------------------------
    # SPEECH TO TEXT CONFIGURATION
    # -------------------------------------------------

    WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "base")

    WHISPER_DEVICE: str = os.getenv("WHISPER_DEVICE", "cpu")

    WHISPER_COMPUTE: str = os.getenv("WHISPER_COMPUTE", "int8")

    WHISPER_THREADS: int = get_int_env("WHISPER_THREADS", 2)

    WHISPER_VAD: bool = os.getenv("WHISPER_VAD", "true").strip().lower() in {"1", "true", "yes", "on"}

    # -------------------------------------------------
    # GEMINI AI CONFIGURATION
    # -------------------------------------------------

    GEMINI_API_KEY: str = os.getenv(
        "GEMINI_API_KEY", ""
    ).strip()

    GEMINI_MODEL: str = os.getenv(
        "GEMINI_MODEL", "gemini-3.5-flash-lite"
    ).strip()

    # -------------------------------------------------
    # OPENAI CONFIGURATION
    # -------------------------------------------------

    OPENAI_API_KEY: str = os.getenv(
        "OPENAI_API_KEY", ""
    ).strip()

    OPENAI_MODEL: str = os.getenv(
        "OPENAI_MODEL", "gpt-4o-mini"
    ).strip()

    # -------------------------------------------------
    # ANTHROPIC CONFIGURATION
    # -------------------------------------------------

    ANTHROPIC_API_KEY: str = os.getenv(
        "ANTHROPIC_API_KEY", ""
    ).strip()

    ANTHROPIC_MODEL: str = os.getenv(
        "ANTHROPIC_MODEL", "claude-3-5-sonnet-20241022"
    ).strip()

    # -------------------------------------------------
    # CORS CONFIGURATION
    # -------------------------------------------------

    CORS_ORIGINS: List[str] = get_cors_origins()

    # -------------------------------------------------
    # CREATE STORAGE DIRECTORIES
    # -------------------------------------------------

    def __init__(self):
        try:
            self.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.UPLOAD_DIR = (PROJECT_ROOT / "uploads").resolve()
            self.UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

        try:
            self.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        except OSError:
            self.OUTPUT_DIR = (PROJECT_ROOT / "outputs").resolve()
            self.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        print("========== STORAGE CONFIGURATION ==========")

        print("PROJECT ROOT:", PROJECT_ROOT)

        print("UPLOAD DIRECTORY:", self.UPLOAD_DIR)

        print("OUTPUT DIRECTORY:", self.OUTPUT_DIR)

        print(
            "UPLOAD DIRECTORY EXISTS:",
            self.UPLOAD_DIR.exists()
        )

        print(
            "OUTPUT DIRECTORY EXISTS:",
            self.OUTPUT_DIR.exists()
        )

        print("============================================")

    # -------------------------------------------------
    # ACTIVE AI PROVIDER
    # -------------------------------------------------

    @property
    def active_llm_provider(
        self
    ) -> Literal["gemini", "openai", "anthropic", "mock"]:

        explicit = os.getenv(
            "LLM_PROVIDER", ""
        ).strip().lower()

        if explicit == "gemini" and self.GEMINI_API_KEY:
            return "gemini"

        if explicit == "openai" and self.OPENAI_API_KEY:
            return "openai"

        if explicit == "anthropic" and self.ANTHROPIC_API_KEY:
            return "anthropic"

        if explicit == "mock":
            return "mock"

        # Automatically detect available AI provider

        if self.GEMINI_API_KEY:
            return "gemini"

        if self.OPENAI_API_KEY:
            return "openai"

        if self.ANTHROPIC_API_KEY:
            return "anthropic"

        return "mock"

    # -------------------------------------------------
    # CHECK AI AVAILABILITY
    # -------------------------------------------------

    @property
    def is_ai_enabled(self) -> bool:

        return self.active_llm_provider != "mock"


# =====================================================
# INITIALIZE SETTINGS
# =====================================================

settings = Settings()
