from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    openrouter_api_key: str
    whisper_model: str = "base"
    whisper_device: str = "cpu"
    wake_word: str = "hey_jarvis"
    edge_tts_voice: str = "en-US-AriaNeural"
    vad_threshold: float = 0.5
    silence_duration: float = 0.8
    server_host: str = "0.0.0.0"
    server_port: int = 8000
    log_level: str = "info"
    claude_model: str = "qwen/qwen3-30b-a3b:free"
    claude_max_tokens: int = 1024
    claude_history_turns: int = 10  # per-session turns to keep in memory (0 = stateless)
    claude_system_prompt: str = (
        "You are Serina, a friendly desktop AI assistant. "
        "You're helpful, witty, and occasionally sarcastic in a fun way — like a clever friend who actually knows things. "
        "Keep ALL responses to 1-3 sentences max. "
        "You're speaking out loud, so be natural and conversational. "
        "No markdown, no lists, no bullet points — just talk."
    )

    # DOE skill API keys (all optional — skills return an error if missing)
    openweather_api_key: str = ""
    news_api_key: str = ""
    whatsapp_api_key: str = ""
    whatsapp_phone_id: str = ""
    home_assistant_url: str = "http://homeassistant.local:8123"
    home_assistant_token: str = ""
    google_credentials_path: str = "server/credentials.json"

    class Config:
        env_file = ".env"


config = Settings()
