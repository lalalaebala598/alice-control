"""Known Yandex Station platform IDs reported by local device discovery."""

from __future__ import annotations


PLATFORM_MODELS = {
    "yandexstation": "Яндекс Станция (1-е поколение)",
    "yandexmini": "Яндекс Станция Мини",
    "yandexmicro": "Яндекс Станция Лайт",
    "yandexmini_2": "Яндекс Станция Мини 2",
    "plum": "Яндекс Станция Лайт 2",
    "bergamot": "Яндекс Станция Мини 3",
    "pickle": "Яндекс Станция Мини 3 Про",
    "cucumber": "Яндекс Станция Миди",
    "yandexmidi": "Яндекс Станция 2",
    "yandexstation_2": "Яндекс Станция Макс",
    "orion": "Яндекс Станция 3",
    "chiron": "Яндекс Станция Дуо Макс",
    "mango": "Яндекс Станция Стрит",
}


def guess_station_model(platform: str) -> str:
    """Use a known platform ID and leave unknown firmware names generic."""
    return PLATFORM_MODELS.get(str(platform or "").strip().lower(), "Яндекс Станция")
