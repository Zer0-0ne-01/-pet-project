#level.py
"""Арены сетевого режима, общие для клиента и авторитарного сервера."""

from typing import NamedTuple

from shared.config import HEIGHT, WIDTH

_MAP_SCALE_X = WIDTH / 1024
_MAP_SCALE_Y = HEIGHT / 768


class Platform(NamedTuple):
    x: float
    y: float
    w: float
    h: float


class GameMap(NamedTuple):
    map_id: str
    name: str
    background: tuple
    platform_color: tuple
    platform_top_color: tuple
    platforms: tuple


GROUND_HEIGHT = round(60 * _MAP_SCALE_Y)
GROUND_Y = HEIGHT - GROUND_HEIGHT


def _platform(x, y, width, height):
    return Platform(
        round(x * _MAP_SCALE_X),
        round(y * _MAP_SCALE_Y),
        round(width * _MAP_SCALE_X),
        round(height * _MAP_SCALE_Y),
    )


# Цвета как в ROUNDS: глубокий темный фон, платформы чуть светлее
ARENA_BACKGROUND = (24, 24, 32)
PLATFORM_COLOR = (45, 45, 55)
PLATFORM_TOP_COLOR = (80, 80, 95)

MAPS = (
    GameMap(
        "classic", "Классика", ARENA_BACKGROUND, PLATFORM_COLOR, PLATFORM_TOP_COLOR,
        (
            Platform(0, GROUND_Y, WIDTH, GROUND_HEIGHT),
            _platform(150, 620, 180, 24),
            _platform(780, 620, 180, 24),
            _platform(480, 510, 200, 24),
        ),
    ),
    GameMap(
        "crossfire", "Перекрёстный огонь",
        ARENA_BACKGROUND, PLATFORM_COLOR, PLATFORM_TOP_COLOR,
        (
            Platform(0, GROUND_Y, WIDTH, GROUND_HEIGHT),
            _platform(95, 610, 210, 24),
            _platform(719, 610, 210, 24),
            _platform(407, 560, 210, 24),
            _platform(235, 465, 180, 24),
            _platform(609, 465, 180, 24),
        ),
    ),
    GameMap(
        "towers", "Башни", ARENA_BACKGROUND, PLATFORM_COLOR, PLATFORM_TOP_COLOR,
        (
            Platform(0, GROUND_Y, WIDTH, GROUND_HEIGHT),
            _platform(120, 620, 190, 24),
            _platform(714, 620, 190, 24),
            _platform(418, 620, 188, 24),
            _platform(265, 510, 185, 24),
            _platform(574, 510, 185, 24),
        ),
    ),
    GameMap(
        "high_ground", "Высота",
        ARENA_BACKGROUND, PLATFORM_COLOR, PLATFORM_TOP_COLOR,
        (
            Platform(0, GROUND_Y, WIDTH, GROUND_HEIGHT),
            _platform(80, 630, 200, 24),
            _platform(744, 630, 200, 24),
            _platform(300, 545, 180, 24),
            _platform(544, 545, 180, 24),
            _platform(422, 435, 180, 24),
        ),
    ),
)

_MAP_BY_ID = {game_map.map_id: game_map for game_map in MAPS}


def get_map(map_id: str) -> GameMap:
    """Возвращает арену по ID; неизвестный ID считается ошибкой протокола."""
    return _MAP_BY_ID[map_id]


def get_platforms():
    """Сохраняет старый API: платформы стартовой арены."""
    return MAPS[0].platforms