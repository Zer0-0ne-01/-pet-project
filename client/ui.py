# client/ui.py
"""Переиспользуемые UI-элементы: кнопка, HUD, прицел."""

from functools import lru_cache
import math
import random

import pygame
import pygame.gfxdraw

from shared.config import (
    UI_TEXT, HP_BACK, HP_FILL, HP_FILL_LOW,
    BUTTON_BG, BUTTON_BG_HOVER, BUTTON_TEXT,
)
from client.display import to_canvas_position

INK = (8, 12, 24)
PANEL = (14, 22, 38)
CYAN = (57, 242, 255)
CORAL = (255, 83, 190)
GOLD = (255, 215, 92)


def draw_aa_circle(surface, color, center, radius, width=0):
    """Draw a circle with antialiased edges."""
    x, y = round(center[0]), round(center[1])
    radius = max(0, round(radius))
    if width:
        pygame.draw.circle(surface, color, (x, y), radius, width)
        pygame.gfxdraw.aacircle(surface, x, y, radius, color)
    else:
        pygame.gfxdraw.filled_circle(surface, x, y, radius, color)
        pygame.gfxdraw.aacircle(surface, x, y, radius, color)


def draw_aa_line(surface, color, start, end, width=1):
    """Draw an antialiased line, preserving the requested stroke width."""
    start = round(start[0]), round(start[1])
    end = round(end[0]), round(end[1])
    if width <= 1:
        pygame.draw.aaline(surface, color, start, end)
        return

    dx, dy = end[0] - start[0], end[1] - start[1]
    length = (dx * dx + dy * dy) ** 0.5
    if not length:
        draw_aa_circle(surface, color, start, width // 2)
        return

    half_width = width / 2
    offset_x = -dy * half_width / length
    offset_y = dx * half_width / length
    points = [
        (round(start[0] + offset_x), round(start[1] + offset_y)),
        (round(end[0] + offset_x), round(end[1] + offset_y)),
        (round(end[0] - offset_x), round(end[1] - offset_y)),
        (round(start[0] - offset_x), round(start[1] - offset_y)),
    ]
    pygame.gfxdraw.filled_polygon(surface, points, color)
    pygame.gfxdraw.aapolygon(surface, points, color)


@lru_cache(maxsize=4)
def _make_arcade_backdrop(width, height):
    background = pygame.Surface((width, height)).convert()
    top = (8, 5, 22)
    bottom = (20, 12, 52)
    for y in range(height):
        amount = y / max(1, height - 1)
        color = tuple(round(a + (b - a) * amount) for a, b in zip(top, bottom))
        pygame.draw.line(background, color, (0, y), (width, y))

    atmosphere = pygame.Surface((width, height), pygame.SRCALPHA)
    for center, radius, color in (
        ((round(width * 0.22), round(height * 0.30)), round(width * 0.30), (91, 24, 117)),
        ((round(width * 0.78), round(height * 0.40)), round(width * 0.28), (24, 53, 131)),
        ((width // 2, round(height * 0.72)), round(width * 0.35), (20, 91, 113)),
    ):
        for layer in range(32, 0, -1):
            glow_radius = max(1, radius * layer // 32)
            alpha = max(1, round(1 + (32 - layer) * 0.35))
            pygame.draw.circle(atmosphere, (*color, alpha), center, glow_radius)
    background.blit(atmosphere, (0, 0))

    rng = random.Random(width * 31 + height)
    for _ in range(max(50, width * height // 9000)):
        x, y = rng.randrange(width), rng.randrange(height)
        color = rng.choice(((89, 119, 192), (71, 215, 220), (174, 100, 219)))
        pygame.draw.circle(background, color, (x, y), rng.choice((1, 1, 2)))

    focus_size = (max(1, width // 3), max(1, height // 3))
    background = pygame.transform.smoothscale(
        pygame.transform.smoothscale(background, focus_size), (width, height),
    )
    horizon = round(height * 0.47)
    grid = pygame.Surface((width, height), pygame.SRCALPHA)
    for index in range(-9, 10):
        bottom_x = width // 2 + index * (width // 8)
        draw_aa_line(
            grid, (64, 111, 196, 72), (width // 2, horizon), (bottom_x, height),
        )
    for index in range(1, 12):
        amount = (index / 11) ** 2
        y = round(horizon + (height - horizon) * amount)
        alpha = round(18 + amount * 40)
        draw_aa_line(grid, (75, 141, 215, alpha), (0, y), (width, y))
    background.blit(grid, (0, 0))

    vignette = pygame.Surface((width, height), pygame.SRCALPHA)
    for inset in range(0, min(width, height) // 2, 8):
        alpha = round(18 * (1 - inset / (min(width, height) / 2)))
        if alpha > 0:
            pygame.draw.rect(
                vignette, (3, 2, 14, alpha),
                (inset, inset, width - inset * 2, height - inset * 2), 8,
            )
    background.blit(vignette, (0, 0))
    lens = pygame.Surface((width, height), pygame.SRCALPHA)
    pygame.draw.line(lens, (255, 58, 183, 22), (1, 0), (1, height), 2)
    pygame.draw.line(lens, (61, 220, 255, 18), (width - 2, 0), (width - 2, height), 2)
    background.blit(lens, (0, 0))
    return background


def draw_arcade_backdrop(screen, now=0.0, animate=True, parallax=(0.0, 0.0)):
    """Draw the shared holographic arena backdrop."""
    width, height = screen.get_size()
    background = _make_arcade_backdrop(width, height)
    offset_x, offset_y = round(parallax[0]), round(parallax[1])
    screen.blit(background, (offset_x, offset_y))
    if offset_x:
        screen.blit(background, (offset_x - width if offset_x > 0 else offset_x + width, offset_y))
    if offset_y:
        screen.blit(background, (offset_x, offset_y - height if offset_y > 0 else offset_y + height))
    if offset_x and offset_y:
        screen.blit(
            background,
            (offset_x - width if offset_x > 0 else offset_x + width,
             offset_y - height if offset_y > 0 else offset_y + height),
        )
    drift = now if animate else now * 0.45
    for index in range(18):
        x = int((index * 173 + math.sin(drift * 0.16 + index) * 18) % width)
        y = int((index * 97 + drift * (7 + index % 5)) % height)
        color = (17, 37 + index % 4 * 3, 64 + index % 4 * 5)
        pygame.draw.line(screen, color, (x, y), (x + 1, y + 5 + index % 8), 1)
    scan_y = int((drift * 19) % height)
    pygame.draw.line(screen, (29, 67, 114), (0, scan_y), (width, scan_y), 1)
    screen.blit(_make_fog_and_scanlines(width, height), (0, 0))


@lru_cache(maxsize=4)
def _make_fog_and_scanlines(width, height):
    overlay = pygame.Surface((width, height), pygame.SRCALPHA)
    fog_height = max(1, height // 3)
    for row in range(fog_height):
        progress = row / fog_height
        alpha = round(4 + progress * progress * 62)
        pygame.draw.line(
            overlay, (18, 17, 49, alpha), (0, height - fog_height + row),
            (width, height - fog_height + row),
        )
    for y in range(2, height, 5):
        pygame.draw.line(overlay, (8, 8, 20, 24), (0, y), (width, y))
    return overlay


def draw_color_orb(surface, center, color, radius, selected=False):
    """Draw a glossy, dimensional color selector."""
    x, y = center
    draw_aa_circle(surface, (3, 5, 18), (x + 1, y + 3), radius + 2)
    draw_aa_circle(surface, tuple(channel // 3 for channel in color), center, radius + 1)
    draw_aa_circle(surface, color, center, radius - 2)
    for step in range(1, 4):
        highlight = tuple(
            round(channel + (255 - channel) * (0.42 - step * 0.08))
            for channel in color
        )
        draw_aa_circle(surface, highlight, (x - step, y - step), radius - 2 - step)
    draw_aa_circle(surface, (236, 253, 255), (x - radius // 3, y - radius // 3),
                   max(1, radius // 5))
    if selected:
        draw_aa_circle(surface, (240, 252, 255), center, radius + 4, 2)


@lru_cache(maxsize=4)
def _make_bottom_scrim(width, height):
    scrim_height = min(height, 148)
    scrim = pygame.Surface((width, scrim_height), pygame.SRCALPHA)
    for y in range(scrim_height):
        alpha = round(140 * (y / max(1, scrim_height - 1)) ** 1.8)
        pygame.draw.line(scrim, (5, 4, 19, alpha), (0, y), (width, y))
    return scrim


def draw_bottom_scrim(surface):
    scrim = _make_bottom_scrim(*surface.get_size())
    surface.blit(scrim, (0, surface.get_height() - scrim.get_height()))


def draw_ambient_grain(surface, now):
    """Subtle animated film grain and CRT scanline shimmer."""
    width, height = surface.get_size()
    grain = _make_grain(width, height, int(now * 18))
    surface.blit(grain, (0, 0))


@lru_cache(maxsize=2)
def _make_grain(width, height, seed):
    rng = random.Random(seed)
    grain = pygame.Surface((width, height), pygame.SRCALPHA)
    for _ in range(max(24, width * height // 12000)):
        x, y = rng.randrange(width), rng.randrange(height)
        shade = rng.choice((118, 160, 190))
        grain.set_at((x, y), (shade, shade, shade, rng.randrange(5, 13)))
    return grain


def _chamfer_points(rect, cut=12):
    return [
        (rect.left + cut, rect.top), (rect.right - cut, rect.top),
        (rect.right, rect.top + cut), (rect.right, rect.bottom - cut),
        (rect.right - cut, rect.bottom), (rect.left + cut, rect.bottom),
        (rect.left, rect.bottom - cut), (rect.left, rect.top + cut),
    ]


def draw_panel(surface, rect, fill=PANEL, border=CYAN, radius=12):
    sample = surface.subsurface(rect).copy()
    reduced_size = (max(1, rect.width // 8), max(1, rect.height // 8))
    softened = pygame.transform.smoothscale(
        pygame.transform.smoothscale(sample, reduced_size), rect.size,
    )
    surface.blit(softened, rect.topleft)
    panel = pygame.Surface(rect.size, pygame.SRCALPHA)
    local_rect = panel.get_rect()
    points = _chamfer_points(local_rect, min(radius, rect.width // 4, rect.height // 4))
    pygame.gfxdraw.filled_polygon(panel, points, (*fill, 205))
    pygame.gfxdraw.aapolygon(panel, points, border)
    draw_aa_line(panel, border, (radius, 2), (rect.width - radius, 2), 1)
    surface.blit(panel, rect.topleft)


def draw_smooth_panel(surface, rect, fill=PANEL, border=CYAN, radius=12):
    scale = 3
    panel = pygame.Surface((rect.width * scale, rect.height * scale), pygame.SRCALPHA)
    scaled_radius = radius * scale
    pygame.draw.rect(
        panel, (*fill, 220), panel.get_rect(),
        border_radius=scaled_radius,
    )
    pygame.draw.rect(
        panel, (*border, 255), panel.get_rect(),
        width=scale, border_radius=scaled_radius,
    )
    surface.blit(
        pygame.transform.smoothscale(panel, rect.size),
        rect.topleft,
    )


def draw_round_scoreboard(surface, players):
    """Show each player's color-coded round score without text labels."""
    panel_width = 88
    row_height = 26
    panel = pygame.Rect(
        surface.get_width() - panel_width - 16, 14,
        panel_width, 12 + row_height * len(players),
    )
    draw_panel(surface, panel, fill=(9, 16, 29), border=(54, 113, 139), radius=8)

    for index, player in enumerate(players.values()):
        y = panel.y + 6 + index * row_height
        marker_left = panel.x + 10
        permanent_squares = player.score_squares
        for square_index in range(permanent_squares):
            marker = pygame.Rect(marker_left + square_index * 20, y + 3, 14, 14)
            pygame.draw.rect(surface, player.color, marker)
            pygame.draw.rect(surface, (235, 248, 255), marker, 1)
        if player.round_streak > 0:
            triangle = (
                (marker_left + permanent_squares * 20, y + 3),
                (marker_left + permanent_squares * 20 + 14, y + 3),
                (marker_left + permanent_squares * 20 + 14, y + 17),
            )
            pygame.draw.polygon(surface, player.color, triangle)
            pygame.draw.polygon(surface, (235, 248, 255), triangle, 1)


class Button:
    """Прямоугольная кнопка с hover-состоянием и action-строкой."""

    def __init__(self, text, rect, font, action):
        self.text = text
        self.rect = pygame.Rect(rect)
        self.font = font
        self.action = action
        self.hovered = False

    def handle_event(self, event):
        """Возвращает action, если по кнопке кликнули, иначе None."""
        if event.type == pygame.MOUSEMOTION:
            self.hovered = self.rect.collidepoint(to_canvas_position(event.pos))
        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            if self.rect.collidepoint(to_canvas_position(event.pos)):
                return self.action
        return None

    def draw(self, surface):
        rect = self.rect.inflate(4, 4) if self.hovered else self.rect
        bg = BUTTON_BG_HOVER if self.hovered else BUTTON_BG
        border = CORAL if self.hovered else CYAN
        draw_smooth_panel(surface, rect, bg, border, 12)
        draw_aa_line(surface, border, (rect.left + 16, rect.bottom - 5),
                     (rect.right - 16, rect.bottom - 5), 2)

        text_surf = self.font.render(self.text.upper(), True, BUTTON_TEXT)
        text_rect = text_surf.get_rect(center=rect.center)
        surface.blit(text_surf, text_rect)


def draw_hud(screen, font, hp, max_hp, score):
    """Минималистичный HUD: только текст и тонкая полоска HP."""
    # Текст HP
    hp_text = font.render(f"HP {int(hp)}", True, UI_TEXT)
    screen.blit(hp_text, (20, 20))

    # Тонкая полоска здоровья под текстом
    bar_x, bar_y = 20, 45
    bar_w, bar_h = 100, 4
    
    pygame.draw.rect(screen, HP_BACK, (bar_x, bar_y, bar_w, bar_h), border_radius=2)
    ratio = 0.0 if max_hp <= 0 else max(0.0, min(1.0, hp / max_hp))
    fill_w = int(bar_w * ratio)
    color = HP_FILL if ratio > 0.3 else HP_FILL_LOW
    if fill_w > 0:
        pygame.draw.rect(screen, color, (bar_x, bar_y, fill_w, bar_h), border_radius=2)

    # Очки
    score_text = font.render(f"SCORE {score}", True, UI_TEXT)
    screen.blit(score_text, (20, 60))


def draw_crosshair(screen, pos):
    """Bright, precise reticle for the neon arena."""
    x, y = pos
    draw_aa_circle(screen, (10, 18, 28), (x, y), 8, 2)
    draw_aa_circle(screen, CYAN, (x, y), 2)
    draw_aa_line(screen, CYAN, (x - 12, y), (x - 5, y), 2)
    draw_aa_line(screen, CYAN, (x + 5, y), (x + 12, y), 2)
    draw_aa_line(screen, CYAN, (x, y - 12), (x, y - 5), 2)
    draw_aa_line(screen, CYAN, (x, y + 5), (x, y + 12), 2)