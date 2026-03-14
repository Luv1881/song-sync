from pathlib import Path

from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    apple_team_id: str = ""
    apple_key_id: str = ""
    apple_private_key_path: str = "AuthKey.p8"
    apple_storefront: str = "us"

    ytmusic_auth_path: str = "oauth.json"

    sync_time: str = "03:00"
    sync_timezone: str = "UTC"

    discord_webhook_url: str = ""

    db_path: str = str(Path(__file__).parent / "data" / "sync.db")
    log_dir: str = str(Path(__file__).parent / "logs")

    model_config = {"env_file": ".env", "env_file_encoding": "utf-8"}

    @property
    def sync_hour(self) -> int:
        return int(self.sync_time.split(":")[0])

    @property
    def sync_minute(self) -> int:
        return int(self.sync_time.split(":")[1])


settings = Settings()
