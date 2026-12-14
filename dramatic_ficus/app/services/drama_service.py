import json
import random
from pathlib import Path

from app.domain import PlantStatus, validate_drama


class DramaService:
    def __init__(self, pool_path: Path, rng: random.Random | None = None) -> None:
        self.pool_path = pool_path
        self.rng = rng if rng is not None else random.Random()
        self._pool: dict[PlantStatus, dict[int, tuple[str, ...]]] = {}

    def load(self) -> None:
        if self._pool:
            return
        try:
            raw = json.loads(self.pool_path.read_text(encoding="utf-8"))
        except OSError as error:
            raise ValueError(f"Не удалось прочитать файл реплик {self.pool_path}: {error.strerror}") from error
        except UnicodeError as error:
            raise ValueError(f"Файл реплик {self.pool_path} должен быть в UTF-8") from error
        except json.JSONDecodeError as error:
            raise ValueError(
                f"Некорректный JSON в файле реплик {self.pool_path}, строка {error.lineno}, "
                f"столбец {error.colno}"
            ) from error

        if not isinstance(raw, dict):
            raise ValueError("Пул реплик должен быть объектом JSON")
        pool: dict[PlantStatus, dict[int, tuple[str, ...]]] = {}
        for status in PlantStatus:
            levels = raw.get(status.value)
            if not isinstance(levels, dict):
                raise ValueError(f"В пуле реплик отсутствует объект {status.value}")
            pool[status] = {}
            for level in range(1, 6):
                phrases = levels.get(str(level))
                if not isinstance(phrases, list) or not phrases or any(
                    not isinstance(phrase, str) or not phrase.strip() for phrase in phrases
                ):
                    raise ValueError(
                        f"Для {status.value}/{level} нужен непустой список непустых строк"
                    )
                pool[status][level] = tuple(phrases)
        self._pool = pool

    def choose_message(self, status: PlantStatus, drama_level: int) -> str:
        validate_drama(drama_level)
        if not self._pool:
            raise RuntimeError("Пул реплик ещё не загружен")
        return self.rng.choice(self._pool[status][drama_level])
