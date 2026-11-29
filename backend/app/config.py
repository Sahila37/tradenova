from pydantic_settings import BaseSettings
class Settings(BaseSettings):
    database_url: str
    secret_key: str
    token_minutes: int = 60
    smtp_host: str = "smtp.gmail.com"      # email for password-reset codes; empty user/password = not set up
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = ""
    groww_api_key: str = ""                # Groww Cloud API key + secret (read-only use). Set by setup_groww.ps1. Empty = Not Connected
    groww_api_secret: str = ""
    anthropic_api_key: str = ""            # optional: AI wording for explanations (words only). Set by setup_ai.ps1
    anthropic_model: str = "claude-haiku-5-5"
    model_config = {"env_file": ".env"}
settings = Settings()
