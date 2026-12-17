from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file='.env', extra='ignore')
    database_url: str
    jwt_secret: str = Field(min_length=32)
    access_token_minutes: int = Field(default=60, gt=0, le=1440)
    cors_origins: str = 'http://localhost:5173,http://127.0.0.1:5173'

    @property
    def origins(self):
        return [x.strip() for x in self.cors_origins.split(',') if x.strip()]

settings = Settings()
if settings.jwt_secret.startswith('REPLACE_WITH'):
    raise RuntimeError('Set a random JWT_SECRET in .env')
