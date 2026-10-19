"""Полноэкранный вывод с сохранением логических координат игры."""

import pygame

from shared.config import HEIGHT, WIDTH


def ensure_fullscreen():
    """Создаёт полноэкранное окно в текущем разрешении дисплея."""
    display_surface = pygame.display.get_surface()
    if (display_surface is None
            or not display_surface.get_flags() & pygame.FULLSCREEN):
        return pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
    return display_surface


def create_canvas():
    """Создаёт поверхность игрового разрешения после инициализации дисплея."""
    ensure_fullscreen()
    return pygame.Surface((WIDTH, HEIGHT)).convert()


def _viewport(display_surface):
    display_width, display_height = display_surface.get_size()
    scale = min(display_width / WIDTH, display_height / HEIGHT)
    viewport_width = round(WIDTH * scale)
    viewport_height = round(HEIGHT * scale)
    return pygame.Rect(
        (display_width - viewport_width) // 2,
        (display_height - viewport_height) // 2,
        viewport_width,
        viewport_height,
    )


def to_canvas_position(position):
    """Переводит координату мыши с полноэкранной поверхности в игровую."""
    display_surface = ensure_fullscreen()
    viewport = _viewport(display_surface)
    return (
        round((position[0] - viewport.x) * WIDTH / viewport.width),
        round((position[1] - viewport.y) * HEIGHT / viewport.height),
    )


def mouse_canvas_position():
    return to_canvas_position(pygame.mouse.get_pos())


def present(canvas):
    """Показывает игровую поверхность на дисплее с сохранением пропорций."""
    display_surface = ensure_fullscreen()
    viewport = _viewport(display_surface)
    display_surface.fill((3, 4, 17))
    scaled_canvas = pygame.transform.smoothscale(canvas, viewport.size)
    display_surface.blit(scaled_canvas, viewport.topleft)
    pygame.display.flip()
