import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import dotenv_values

from app.domain import HEALTHY_MIN, THIRSTY_MIN, ValidationError, validate_drama, validate_humidity

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_HISTORY_LIMIT = 30
MAX_HISTORY_LIMIT = 100


@dataclass(frozen=True)
class Settings:
    bot_token: str
    db_path: Path
    drama_pool_path: Path
    host: str = "127.0.0.1"
    port: int = 8000
    initial_humidity: int = 60
    initial_drama: int = 3
    water_step: int = 20
    dry_step: int = 20
    drying_interval_seconds: int = 60
    drying_amount: int = 1
    check_interval_seconds: int = 5
    notification_cooldown_seconds: int = 60
    healthy_min: int = HEALTHY_MIN
    thirsty_min: int = THIRSTY_MIN

    def __post_init__(self) -> None:
        if self.host != "127.0.0.1":
            raise ValueError("Хост панели должен быть 127.0.0.1")
        try:
            validate_humidity(self.initial_humidity)
            validate_drama(self.initial_drama)
            validate_humidity(self.healthy_min)
            validate_humidity(self.thirsty_min)
        except ValidationError as error:
            raise ValueError(str(error)) from error
        if not 0 < self.thirsty_min < self.healthy_min:
            raise ValueError("Пороги влажности должны удовлетворять 0 < thirsty_min < healthy_min")
        ranges = {
            "port": 65535,
            "water_step": 100,
            "dry_step": 100,
            "drying_amount": 100,
            "drying_interval_seconds": None,
            "check_interval_seconds": None,
            "notification_cooldown_seconds": None,
        }
        for name, maximum in ranges.items():
            value = getattr(self, name)
            if type(value) is not int or value < 1 or (maximum is not None and value > maximum):
                allowed = f"от 1 до {maximum}" if maximum is not None else "больше нуля"
                raise ValueError(f"{name.upper()} должен быть целым числом {allowed}")

    @classmethod
    def from_env(cls) -> "Settings":
        env = {**dotenv_values(PROJECT_ROOT / ".env"), **os.environ}
        token = (env.get("BOT_TOKEN") or "").strip()
        if not token:
            raise ValueError("Укажите BOT_TOKEN в файле .env")
        db_path = PROJECT_ROOT / (env.get("DB_PATH") or "runtime/ficus.db")

        numbers = {}
        for name in (
            "port", "initial_humidity", "initial_drama", "water_step", "dry_step",
            "drying_amount", "drying_interval_seconds", "check_interval_seconds",
            "notification_cooldown_seconds", "healthy_min", "thirsty_min",
        ):
            raw = env.get(name.upper())
            if raw is not None:
                try:
                    numbers[name] = int(raw)
                except ValueError:
                    raise ValueError(f"{name.upper()} должен быть целым числом") from None
        return cls(
            bot_token=token,
            db_path=db_path,
            drama_pool_path=PROJECT_ROOT / "app" / "data" / "drama_pool.json",
            host=env.get("HOST") or "127.0.0.1",
            **numbers,
        )
