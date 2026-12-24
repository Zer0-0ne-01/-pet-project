# client/client.py
"""Сетевой UDP-клиент Shuffling: арена, круглые игроки и стрельба по ЛКМ."""

import argparse
from collections import OrderedDict
from functools import lru_cache
import json
import math
import random
import socket
import time

import pygame
import pygame.gfxdraw

from shared.config import (
    WIDTH, HEIGHT, FPS, BUFFER_SIZE,
    NET_TICK_DT as SERVER_TICK_DT,
    PLAYER_W, PLAYER_H,
    PROJECTILE_RADIUS,
    MAGAZINE_SIZE,
    PLAYER_MAX_HP,
    NET_JOIN_RETRY,
    NET_COLORS,
)
from shared.upgrades import get_max_health, get_shoot_cooldown
from shared.protocol import (
    MSG_JOIN, MSG_INPUT, MSG_SHOOT, MSG_LEAVE,
    MSG_PROFILE, MSG_REJECT, MSG_START, MSG_UPGRADE, MSG_WELCOME, MSG_STATE,
)
from shared.level import get_map
from client.ui import (
    draw_arcade_backdrop, draw_crosshair, draw_panel,
    draw_round_scoreboard, draw_aa_circle, draw_aa_line, CYAN, CORAL, GOLD,
    draw_color_orb, draw_bottom_scrim, draw_ambient_grain,
)
from client.display import (
    create_canvas, ensure_fullscreen, mouse_canvas_position, present,
    to_canvas_position,
)


class RemotePlayer:
    """Сглаженное представление игрока в клиенте (интерполяция)."""

    def __init__(self, pid, x, y, color, facing, on_ground, now,
                 name="player", hp=100, alive=True, score=0, upgrades=None,
                 ammo=MAGAZINE_SIZE, reloading=False, reload_time=0.0,
                 reload_duration=0.0, eyes_style=0, mouth_style=0,
                 weapon_style=0, round_streak=0, score_squares=0,
                 block_active=False, block_ready=True):
        self.pid = pid
        self.color = color
        self.facing = facing
        self.on_ground = on_ground
        self.landed_at = 0.0
        self.name = name
        self.hp = hp
        self.alive = alive
        self.score = score
        self.upgrades = upgrades or {}
        self.ammo = ammo
        self.reloading = reloading
        self.reload_time = reload_time
        self.reload_duration = reload_duration
        self.eyes_style = eyes_style
        self.mouth_style = mouth_style
        self.weapon_style = weapon_style
        self.round_streak = round_streak
        self.score_squares = score_squares
        self.block_active = block_active
        self.block_ready = block_ready
        self.vx = 0.0
        self.vy = 0.0
        self.anim_phase = 0.0  # Фаза для анимации ходьбы
        self.hurt_at = 0.0

        self.prev_x = x
        self.prev_y = y
        self.target_x = x
        self.target_y = y
        self.snapshot_time = now

    def push_snapshot(self, x, y, color, facing, on_ground, now,
                      name, hp, alive, score, upgrades, vx, vy,
                      ammo, reloading, reload_time, reload_duration,
                      eyes_style, mouth_style, weapon_style, round_streak,
                      score_squares, block_active=False, block_ready=True):
        if on_ground and not self.on_ground:
            self.landed_at = now
        t = min(1.0, (now - self.snapshot_time) / SERVER_TICK_DT)
        self.prev_x += (self.target_x - self.prev_x) * t
        self.prev_y += (self.target_y - self.prev_y) * t
        self.target_x = x
        self.target_y = y
        self.snapshot_time = now
        self.color = color
        self.facing = facing
        self.on_ground = on_ground
        self.name = name
        self.hp = hp
        self.alive = alive
        self.score = score
        self.upgrades = upgrades
        self.ammo = ammo
        self.reloading = reloading
        self.reload_time = reload_time
        self.reload_duration = reload_duration
        self.eyes_style = eyes_style
        self.mouth_style = mouth_style
        self.weapon_style = weapon_style
        self.round_streak = round_streak
        self.score_squares = score_squares
        self.block_active = block_active
        self.block_ready = block_ready
        self.vx = vx
        self.vy = vy

    def render_pos(self, now):
        t = min(1.0, (now - self.snapshot_time) / SERVER_TICK_DT)
        x = self.prev_x + (self.target_x - self.prev_x) * t
        y = self.prev_y + (self.target_y - self.prev_y) * t
        return x, y


class RemoteProjectile:
    """Снаряд на клиенте с баллистической экстраполяцией позиции."""

    def __init__(self, pid, x, y, vx, vy, color, effect, gravity, now):
        self.pid = pid
        self.color = color
        self.effect = effect
        self.gravity = gravity
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.updated_at = now

    def push_snapshot(self, x, y, vx, vy, color, effect, gravity, now):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.color = color
        self.effect = effect
        self.gravity = gravity
        self.updated_at = now

    def render_pos(self, now):
        dt = now - self.updated_at
        return (
            self.x + self.vx * dt,
            self.y + self.vy * dt + 0.5 * self.gravity * dt * dt,
        )


# --- ОТРИСОВКА ---

_TEXT_CACHE = OrderedDict()


def _cached_text(font, text, color):
    key = (id(font), text, color)
    surface = _TEXT_CACHE.get(key)
    if surface is None:
        surface = font.render(text, True, color)
        _TEXT_CACHE[key] = surface
        if len(_TEXT_CACHE) > 256:
            _TEXT_CACHE.popitem(last=False)
    else:
        _TEXT_CACHE.move_to_end(key)
    return surface


def _wrap_text(font, text, max_width):
    lines = []
    line = ""
    for word in text.split():
        candidate = f"{line} {word}".strip()
        if line and font.size(candidate)[0] > max_width:
            lines.append(line)
            line = word
        else:
            line = candidate
    if line:
        lines.append(line)
    return lines


class Particle:
    def __init__(self, x, y, vx, vy, color, size, lifetime, square):
        self.x, self.y = x, y
        self.vx, self.vy = vx, vy
        self.color = color
        self.size = size
        self.lifetime = lifetime
        self.age = 0.0
        self.square = square


class ParticleSystem:
    def __init__(self):
        self.particles = []
        self.surface = pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)
        self.shockwaves = []

    def burst(self, x, y, color, count=10, speed=180.0, size=5.0):
        remaining = max(0, 200 - len(self.particles))
        for _ in range(min(count, remaining)):
            angle = random.uniform(0, math.tau)
            velocity = random.uniform(speed * 0.35, speed)
            self.particles.append(Particle(
                x, y,
                math.cos(angle) * velocity,
                math.sin(angle) * velocity,
                color,
                random.uniform(size * 0.5, size * 1.5),
                random.uniform(0.2, 0.4), # Быстро исчезают, как в ROUNDS
                random.choice((True, False)),
            ))

    def impact(self, x, y, color):
        self.burst(x, y, color, count=18, speed=230, size=6)
        self.shockwaves.append((x, y, tuple(color), 0.0, 0.24))

    def update_and_draw(self, screen, dt):
        self.surface.fill((0, 0, 0, 0))
        alive = []
        for particle in self.particles:
            particle.age += dt
            if particle.age >= particle.lifetime:
                continue
            alive.append(particle)
            particle.x += particle.vx * dt
            particle.y += particle.vy * dt
            particle.vx *= max(0.0, 1 - 3.0 * dt)
            particle.vy = particle.vy * max(0.0, 1 - 3.0 * dt) + 200 * dt
            progress = particle.age / particle.lifetime
            radius = max(1, round(particle.size * (1 - progress * 0.8)))
            alpha = round(255 * (1 - progress) ** 2)
            color = (*particle.color, alpha)
            center = (round(particle.x), round(particle.y))
            
            # В ROUNDS частицы — это простые квадраты или круги
            if particle.square:
                rect = pygame.Rect(0, 0, radius * 2, radius * 2)
                rect.center = center
                pygame.draw.rect(self.surface, color, rect)
            else:
                pygame.gfxdraw.filled_circle(self.surface, *center, radius, color)
        rings = []
        for x, y, color, age, lifetime in self.shockwaves:
            age += dt
            if age >= lifetime:
                continue
            progress = age / lifetime
            radius = round(4 + progress * 36)
            alpha = round(180 * (1 - progress))
            pygame.draw.circle(
                self.surface, (*color, alpha), (round(x), round(y)),
                radius, max(1, round(3 * (1 - progress))),
            )
            rings.append((x, y, color, age, lifetime))
        self.shockwaves = rings
        self.particles = alive
        screen.blit(self.surface, (0, 0))


@lru_cache(maxsize=48)
def _make_glow(color, radius, alpha):
    """Кэшированное свечение для снарядов (как в ROUNDS)."""
    margin = radius * 4
    diameter = margin * 2 + 1
    glow = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
    center = (margin, margin)
    for scale, opacity in ((2.5, 0.1), (1.8, 0.2), (1.2, 0.4), (1.0, 0.8)):
        ring_radius = max(1, round(radius * scale))
        ring_color = (*color, round(alpha * opacity))
        pygame.gfxdraw.filled_circle(glow, *center, ring_radius, ring_color)
    return glow


@lru_cache(maxsize=32)
def _make_player_aura(color, diameter):
    aura = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
    center = (diameter // 2, diameter // 2)
    for layer in range(9, 0, -1):
        radius = diameter * layer // 18
        opacity = 7 + (9 - layer) * 4
        pygame.gfxdraw.filled_circle(aura, *center, radius, (*color, opacity))
    return aura


@lru_cache(maxsize=32)
def _make_platform_glow(width, height, color):
    glow = pygame.Surface((width + 28, height + 22), pygame.SRCALPHA)
    pygame.draw.rect(
        glow, (*color, 32), (14, 7, width, height + 12), border_radius=6,
    )
    return glow


@lru_cache(maxsize=32)
def _make_dynamic_light(color, diameter):
    light = pygame.Surface((diameter, diameter), pygame.SRCALPHA)
    center = (diameter // 2, diameter // 2)
    for layer in range(24, 0, -1):
        radius = diameter * layer // 48
        alpha = max(1, round((25 - layer) * 0.8))
        pygame.draw.circle(light, (*color, alpha), center, radius)
    return light


@lru_cache(maxsize=96)
def _make_player_body(color, width, height):
    scale = 4
    body = pygame.Surface((width * scale, height * scale), pygame.SRCALPHA)
    w, h = width * scale, height * scale
    shell = [
        (w // 2, 0), (w * 4 // 5, h // 8), (w, h * 2 // 5),
        (w * 9 // 10, h * 4 // 5), (w * 3 // 5, h),
        (w * 2 // 5, h), (w // 10, h * 4 // 5), (0, h * 2 // 5),
        (w // 5, h // 8),
    ]
    armor_color = tuple(round(channel * 0.30 + 11) for channel in color)
    outline = tuple(round(channel * 0.58) for channel in color)
    pygame.gfxdraw.filled_polygon(body, shell, armor_color)
    pygame.gfxdraw.aapolygon(body, shell, outline)

    inner = [
        (w // 2, h // 10), (w * 4 // 5, h // 4), (w * 4 // 5, h * 3 // 5),
        (w * 3 // 5, h * 4 // 5), (w * 2 // 5, h * 4 // 5),
        (w // 5, h * 3 // 5), (w // 5, h // 4),
    ]
    pygame.gfxdraw.filled_polygon(body, inner, color)
    pygame.gfxdraw.aapolygon(body, inner, tuple(min(255, c + 32) for c in color))
    pygame.draw.line(
        body, tuple(min(255, c + 62) for c in color),
        (w // 3, h // 4), (w * 2 // 3, h // 4), max(1, scale),
    )

    core_center = (w // 2, h * 11 // 20)
    core_radius = max(scale * 2, min(w, h) // 8)
    pygame.draw.circle(body, tuple(round(c * 0.30) for c in color),
                       core_center, core_radius + scale * 2)
    pygame.draw.circle(body, tuple(min(255, c + 44) for c in color),
                       core_center, core_radius)
    pygame.draw.circle(body, (231, 255, 255),
                       (core_center[0] - scale, core_center[1] - scale),
                       max(scale, core_radius // 3))
    return pygame.transform.smoothscale(body, (width, height))


def _draw_capsule(surface, color, start, end, width, highlight=None):
    """Draw a rounded, antialiased limb segment."""
    width = max(2, round(width))
    draw_aa_line(surface, color, start, end, width)
    radius = max(1, width // 2)
    draw_aa_circle(surface, color, start, radius)
    draw_aa_circle(surface, color, end, radius)
    if highlight is not None and width >= 5:
        draw_aa_line(
            surface, highlight, start, end, max(1, width // 4),
        )


@lru_cache(maxsize=48)
def _make_player_shadow(width, height):
    shadow = pygame.Surface((width, height), pygame.SRCALPHA)
    for inset, alpha in ((0, 34), (4, 28), (8, 19), (12, 9)):
        ellipse = pygame.Rect(
            inset, height // 3 + inset // 2,
            max(1, width - inset * 2), max(1, height // 2 - inset),
        )
        pygame.draw.ellipse(shadow, (0, 1, 13, alpha), ellipse)
    return shadow


def _draw_player_face(screen, cx, cy, color, aim_dir, eyes_style, mouth_style,
                      hurt, eye_radius, visual_scale=1.0, now=0.0,
                      player_id=0):
    scale = 4
    face_width = max(1, round(PLAYER_W * visual_scale))
    face_height = max(1, round(PLAYER_H * visual_scale))
    face = pygame.Surface((face_width * scale, face_height * scale), pygame.SRCALPHA)
    center_x = face_width * scale // 2
    center_y = face_height * scale // 2
    unit = visual_scale * scale
    shift_x = round(aim_dir.x * 2 * unit)
    shift_y = round(aim_dir.y * 2 * unit)
    eye_y = center_y - round(7 * unit) + shift_y // 2
    radius = max(2, round(eye_radius * scale))
    blinking = (now + player_id * 0.37) % 3.8 < 0.13
    face_dark = tuple(round(channel * 0.30) for channel in color)
    face_glow = (90, 245, 255)
    eye_y = center_y - round(6 * unit) + shift_y // 2
    eye_radius = max(round(4 * unit), radius + round(2 * unit))

    if eyes_style == 0:
        visor = pygame.Rect(
            center_x - round(13 * unit) + shift_x, eye_y - round(3 * unit),
            round(26 * unit), round(7 * unit),
        )
        pygame.draw.rect(face, face_dark, visor.inflate(round(2 * unit), round(2 * unit)),
                         border_radius=round(4 * unit))
        pygame.draw.rect(
            face, (74, 219, 245) if not blinking else (36, 76, 100),
            visor, border_radius=round(3 * unit),
        )
        if not blinking:
            pygame.draw.line(
                face, (242, 255, 255),
                (visor.x + round(4 * unit), visor.y + round(1.5 * unit)),
                (visor.x + round(10 * unit), visor.y + round(1.5 * unit)),
                max(1, round(unit)),
            )
    elif eyes_style == 1:
        for offset in (-round(7 * unit), round(7 * unit)):
            eye_x = center_x + offset + shift_x
            eye_rect = pygame.Rect(
                eye_x - eye_radius, eye_y - round(5 * unit),
                eye_radius * 2, round(10 * unit),
            )
            pygame.draw.ellipse(face, face_dark, eye_rect.inflate(round(2 * unit), round(2 * unit)))
            pygame.draw.ellipse(
                face, (78, 229, 245) if not blinking else (34, 75, 92),
                eye_rect,
            )
            if not blinking:
                pygame.draw.ellipse(
                    face, (245, 255, 255),
                    pygame.Rect(eye_x - round(2 * unit), eye_y - round(3 * unit),
                                round(3 * unit), round(3 * unit)),
                )
                pygame.draw.ellipse(
                    face, face_dark,
                    pygame.Rect(eye_x + round(unit), eye_y, round(2 * unit),
                                round(3 * unit)),
                )
    else:
        eye_rect = pygame.Rect(
            center_x - round(7 * unit) + shift_x, eye_y - round(7 * unit),
            round(14 * unit), round(14 * unit),
        )
        pygame.draw.ellipse(face, face_dark, eye_rect.inflate(round(3 * unit), round(3 * unit)))
        pygame.draw.ellipse(
            face, (67, 198, 232) if not blinking else (34, 75, 92),
            eye_rect,
        )
        if not blinking:
            pygame.draw.ellipse(
                face, (18, 69, 96),
                eye_rect.inflate(-round(4 * unit), -round(4 * unit)),
            )
            pygame.draw.circle(
                face, (235, 255, 255),
                (eye_rect.centerx - round(2 * unit), eye_rect.centery - round(2 * unit)),
                max(1, round(2 * unit)),
            )

    mouth_y = center_y + round(9 * unit)
    if hurt > 0.1:
        mouth = pygame.Rect(
            center_x - round(3 * unit), mouth_y - round(2 * unit),
            max(2, round(6 * unit)), max(3, round((4 + hurt * 5) * unit)),
        )
        pygame.draw.ellipse(face, face_dark, mouth)
    elif mouth_style == 0:
        _draw_capsule(
            face, face_glow, (center_x - round(4 * unit), mouth_y),
            (center_x + round(4 * unit), mouth_y), max(2, round(unit)),
        )
    elif mouth_style == 2:
        mouth = pygame.Rect(
            center_x - round(4 * unit), mouth_y - round(2 * unit),
            max(2, round(8 * unit)), max(3, round(4 * unit)),
        )
        pygame.draw.ellipse(face, face_dark, mouth)
        for offset in (-round(2 * unit), 0, round(2 * unit)):
            pygame.draw.line(
                face, (66, 177, 197),
                (center_x + offset, mouth.y + round(unit)),
                (center_x + offset, mouth.bottom - round(unit)),
                max(1, round(unit / 2)),
            )
    else:
        points = [
            (
                center_x + round((index - 4) * unit),
                mouth_y + round(
                    2 * unit * (1 - ((index - 4) / 4) ** 2) - unit
                ),
            )
            for index in range(9)
        ]
        for start, end in zip(points, points[1:]):
            _draw_capsule(face, face_glow, start, end, max(2, round(unit)))

    smooth_face = pygame.transform.smoothscale(
        face, (face_width, face_height),
    )
    screen.blit(smooth_face, smooth_face.get_rect(center=(cx, cy)))


def draw_arena_background(screen):
    draw_arcade_backdrop(screen, animate=False)


def draw_dynamic_lighting(screen, players, projectiles, now, shot_at=0.0,
                          shot_position=None):
    for player in players.values():
        if player.alive:
            x, y = player.render_pos(now)
            light = _make_dynamic_light(tuple(player.color), 144)
            screen.blit(
                light, light.get_rect(center=(round(x), round(y))),
            )
    for projectile in projectiles.values():
        x, y = projectile.render_pos(now)
        light = _make_dynamic_light(tuple(projectile.color), 96)
        screen.blit(
            light, light.get_rect(center=(round(x), round(y))),
        )
    if now - shot_at < 0.12 and shot_at > 0 and shot_position is not None:
        alpha = max(0.0, 1.0 - (now - shot_at) / 0.12)
        light = _make_dynamic_light((255, 214, 118), 190)
        light.set_alpha(round(255 * alpha))
        screen.blit(light, light.get_rect(center=shot_position))


@lru_cache(maxsize=1)
def _make_reflection_surface():
    return pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)


def draw_platform_reflections(screen, platforms, players, projectiles, now):
    reflections = _make_reflection_surface()
    reflections.fill((0, 0, 0, 0))
    for platform in platforms:
        left, right = int(platform.x), int(platform.x + platform.w)
        top, bottom = int(platform.y), int(platform.y + platform.h)
        for player in players.values():
            x, y = player.render_pos(now)
            if player.alive and left + 6 <= x <= right - 6 and abs(y + PLAYER_H / 2 - top) < 28:
                reflection = pygame.Rect(round(x - 14), top + 2, 28, min(8, bottom - top - 2))
                pygame.draw.ellipse(reflections, (*player.color, 36), reflection)
        for projectile in projectiles.values():
            x, y = projectile.render_pos(now)
            if left <= x <= right and abs(y - top) < 16:
                pygame.draw.line(
                    reflections, (*projectile.color, 62),
                    (round(x - 9), top + 2), (round(x + 9), top + 2), 2,
                )
    screen.blit(reflections, (0, 0))


def draw_platforms(screen, platforms, platform_color, platform_top_color):
    edge_color = tuple(
        round(channel * 0.25 + neon * 0.75)
        for channel, neon in zip(platform_top_color, CYAN)
    )
    for p in platforms:
        rect = pygame.Rect(int(p.x), int(p.y), int(p.w), int(p.h))
        glow = _make_platform_glow(rect.width, rect.height, edge_color)
        screen.blit(glow, (rect.x - 14, rect.y - 7))

        shadow = pygame.Rect(rect.x + 5, rect.bottom - 1, rect.width - 10, 14)
        pygame.draw.rect(screen, (11, 6, 29), shadow, border_radius=6)
        pygame.draw.rect(screen, (16, 20, 44), rect, border_radius=5)
        pygame.draw.rect(screen, (47, 57, 91), rect, 1, border_radius=5)
        pygame.draw.rect(
            screen, tuple(max(0, channel // 2) for channel in platform_color),
            (rect.x + 3, rect.bottom - 7, rect.width - 6, 4), border_radius=2,
        )
        for inset in range(8, max(8, rect.width - 12), 24):
            panel_x = rect.x + inset
            draw_aa_line(
                screen, (28, 39, 69), (panel_x, rect.top + 6),
                (min(panel_x + 12, rect.right - 4), rect.top + 6), 1,
            )
        draw_aa_line(
            screen, edge_color, (rect.left + 6, rect.top + 1),
            (rect.right - 7, rect.top + 1), 3,
        )
        draw_aa_line(
            screen, tuple(min(255, channel + 55) for channel in edge_color),
            (rect.left + 10, rect.top), (rect.right - 11, rect.top), 1,
        )


def draw_result_icon(screen, center, color, kind):
    x, y = center
    glow = _make_glow(tuple(color), 76, 76)
    screen.blit(glow, glow.get_rect(center=center))
    draw_aa_circle(screen, (12, 19, 36), center, 38)
    draw_aa_circle(screen, color, center, 38, 2)
    if kind == "trophy":
        cup = [(x - 17, y - 19), (x + 17, y - 19), (x + 13, y + 1),
               (x, y + 12), (x - 13, y + 1)]
        pygame.gfxdraw.filled_polygon(screen, cup, color)
        pygame.gfxdraw.aapolygon(screen, cup, (245, 255, 255))
        pygame.draw.arc(screen, color, (x - 29, y - 17, 20, 27), math.pi / 2, math.pi * 1.5, 4)
        pygame.draw.arc(screen, color, (x + 9, y - 17, 20, 27), -math.pi / 2, math.pi / 2, 4)
        draw_aa_line(screen, color, (x, y + 11), (x, y + 23), 5)
        draw_aa_line(screen, color, (x - 14, y + 25), (x + 14, y + 25), 5)
        draw_aa_line(screen, color, (x - 9, y + 18), (x + 9, y + 18), 4)
    elif kind == "check":
        draw_aa_line(screen, color, (x - 19, y), (x - 5, y + 15), 7)
        draw_aa_line(screen, color, (x - 5, y + 15), (x + 21, y - 16), 7)


def draw_player(screen, x, y, color, facing, name, hp, alive, font,
                now, vx, vy, on_ground, player_id, aim_target=None,
                recoil=0.0, landed_at=0.0, max_hp=PLAYER_MAX_HP,
                ammo=MAGAZINE_SIZE, reloading=False, reload_time=0.0,
                reload_duration=0.0, eyes_style=0, mouth_style=0,
                weapon_style=0, hurt_at=0.0, render_scale=1.0,
                show_hud: bool = True, blocking=False, block_ready=True):
    """Draw a unified neon drone with an integrated, aimed weapon module."""
    if not alive:
        return

    landing = max(0.0, 1.0 - (now - landed_at) / 0.15) if landed_at else 0.0
    body_w = max(1, round(PLAYER_W * render_scale * (1.0 + landing * 0.16)))
    body_h = max(1, round(PLAYER_H * render_scale * (1.0 - landing * 0.20)))
    unit = render_scale
    jump_lift = max(0.0, min(1.0, -vy / 650.0))
    moving = abs(vx) > 25
    bob = math.sin(now * 3.2 + player_id) * 1.5 * unit
    if moving and on_ground:
        bob += abs(math.sin(now * 15 + player_id * 1.5)) * 2.0 * unit
    cy_offset = bob - jump_lift * 2 * unit
    cx, cy = int(x), int(y - cy_offset)
    aura_size = max(body_w, body_h) * (2 if render_scale > 1.5 else 3)
    aura = _make_player_aura(tuple(color), aura_size)
    screen.blit(aura, aura.get_rect(center=(cx, cy)))

    shadow = _make_player_shadow(body_w * 2, max(12, body_h))
    screen.blit(
        shadow,
        shadow.get_rect(center=(
            cx, round(y + PLAYER_H * unit * 0.48 + 7 * unit),
        )),
    )

    armor = tuple(round(channel * 0.24 + 10) for channel in color)
    armor_edge = tuple(round(channel * 0.45 + 22) for channel in color)
    pod_width = max(5, round(7 * unit))
    for side in (-1, 1):
        pod_x = cx + side * round(body_w * 0.37)
        pod_top = cy + round(body_h * 0.18)
        pod_bottom = cy + round(body_h * 0.43)
        _draw_capsule(
            screen, armor, (pod_x, pod_top), (pod_x, pod_bottom),
            pod_width, armor_edge,
        )
        glow = tuple(min(255, channel + 90) for channel in color)
        _draw_capsule(
            screen, glow,
            (pod_x, pod_bottom + round(2 * unit)),
            (pod_x, pod_bottom + round((5 + jump_lift * 3) * unit)),
            max(2, round(2 * unit)),
        )

    body_rect = pygame.Rect(0, 0, body_w, body_h)
    body_rect.center = (cx, cy)
    body_surface = _make_player_body(tuple(color), body_w, body_h)
    screen.blit(body_surface, body_surface.get_rect(center=(cx, cy)))

    if aim_target is None:
        aim_target = (cx + facing * 100 * unit, cy)
    aim_angle = math.atan2(aim_target[1] - cy, aim_target[0] - cx)
    aim_dir = pygame.math.Vector2(math.cos(aim_angle), math.sin(aim_angle))
    grip_side = pygame.math.Vector2(-aim_dir.y, aim_dir.x)
    if grip_side.y < 0:
        grip_side = -grip_side
    mount = pygame.math.Vector2(
        cx + aim_dir.x * body_w * 0.48,
        cy + aim_dir.y * body_h * 0.14,
    )
    mount_joint = pygame.math.Vector2(
        cx + aim_dir.x * body_w * 0.25,
        cy + aim_dir.y * body_h * 0.08,
    )
    _draw_capsule(
        screen, armor, (round(mount_joint.x), round(mount_joint.y)),
        (round(mount.x), round(mount.y)), max(5, round(8 * unit)), armor_edge,
    )
    draw_aa_circle(
        screen, armor_edge, (round(mount.x), round(mount.y)),
        max(4, round(5 * unit)),
    )

    def weapon_point(forward, downward):
        position = mount + aim_dir * (forward * unit) + grip_side * (downward * unit)
        return round(position.x), round(position.y)

    if weapon_style == 1:
        weapon_shape = (
            (-8, -5), (14, -5), (21, -2), (22, 1), (15, 4),
            (12, 9), (5, 9), (2, 4), (-7, 2),
        )
        muzzle_distance = 26
    elif weapon_style == 2:
        weapon_shape = (
            (-9, -6), (15, -6), (23, -4), (25, 0), (22, 4),
            (15, 5), (12, 11), (4, 10), (1, 4), (-8, 3),
        )
        muzzle_distance = 29
    else:
        weapon_shape = (
            (-7, -4), (10, -4), (17, -2), (18, 1), (9, 4),
            (7, 10), (1, 9), (-2, 3), (-7, 1),
        )
        muzzle_distance = 20
    weapon_points = [weapon_point(*point) for point in weapon_shape]
    weapon_fill = (18, 31, 49) if weapon_style == 1 else (26, 34, 48)
    weapon_outline = tuple(round(channel * 0.35 + 22) for channel in color)
    pygame.gfxdraw.filled_polygon(screen, weapon_points, weapon_fill)
    pygame.gfxdraw.aapolygon(screen, weapon_points, weapon_outline)
    if weapon_style == 1:
        _draw_capsule(
            screen, (37, 99, 133), weapon_point(11, -5),
            weapon_point(24, -4), max(3, round(4 * unit)),
        )
        _draw_capsule(
            screen, color, weapon_point(2, -1), weapon_point(14, -1),
            max(2, round(2.5 * unit)),
        )
        draw_aa_circle(screen, (218, 255, 255), weapon_point(12, -1),
                       max(1, round(unit)))
    elif weapon_style == 2:
        _draw_capsule(
            screen, (80, 77, 128), weapon_point(12, -5),
            weapon_point(26, -4), max(4, round(6 * unit)),
        )
        _draw_capsule(
            screen, (255, 207, 104), weapon_point(3, -1),
            weapon_point(14, -1), max(3, round(3 * unit)),
        )
        _draw_capsule(
            screen, color, weapon_point(8, 2), weapon_point(17, 2),
            max(2, round(2 * unit)),
        )
    else:
        _draw_capsule(
            screen, (70, 91, 113), weapon_point(7, -5),
            weapon_point(18, -4), max(2, round(2 * unit)),
        )
        _draw_capsule(
            screen, color, weapon_point(1, -1), weapon_point(8, -1),
            max(2, round(2 * unit)),
        )
    muzzle_position = mount + aim_dir * (muzzle_distance * unit)
    if recoil > 0.15:
        flash_radius = round((4 + recoil * 6) * unit)
        flash = _make_glow((255, 215, 92), max(2, flash_radius), round(220 * recoil))
        screen.blit(
            flash,
            flash.get_rect(center=(round(muzzle_position.x), round(muzzle_position.y))),
        )
        draw_aa_circle(
            screen, (255, 249, 186),
            (round(muzzle_position.x), round(muzzle_position.y)),
            max(1, flash_radius // 3),
        )

    hurt = max(0.0, min(1.0, 1.0 - (now - hurt_at) / 0.28)) if hurt_at else 0.0
    eye_radius = max(2, round((2 + recoil * 1.5 + hurt * 2) * unit))
    _draw_player_face(
        screen, cx, cy, color, aim_dir, eyes_style, mouth_style, hurt,
        eye_radius, unit, now, player_id,
    )

    if blocking or show_hud:
        shield_color = (92, 244, 255) if blocking else (
            (110, 190, 210) if block_ready else (75, 88, 112)
        )
        shield_center = pygame.math.Vector2(cx, cy) + aim_dir * (25 * unit)
        shield_side = pygame.math.Vector2(-aim_dir.y, aim_dir.x)
        shield_points = [
            shield_center + aim_dir * (11 * unit),
            shield_center + aim_dir * (4 * unit) + shield_side * (14 * unit),
            shield_center - aim_dir * (8 * unit) + shield_side * (12 * unit),
            shield_center - aim_dir * (13 * unit),
            shield_center - aim_dir * (8 * unit) - shield_side * (12 * unit),
            shield_center + aim_dir * (4 * unit) - shield_side * (14 * unit),
        ]
        shield_points = [(round(point.x), round(point.y)) for point in shield_points]
        if blocking:
            pygame.gfxdraw.filled_polygon(screen, shield_points, (31, 125, 151))
        pygame.gfxdraw.aapolygon(screen, shield_points, shield_color)

    if not show_hud:
        return

    name_surface = _cached_text(font, name, (220, 220, 230))
    segment_width, segment_height, segment_gap = (
        round(8 * unit), max(2, round(3 * unit)), round(2 * unit),
    )
    segments_width = MAGAZINE_SIZE * segment_width + (MAGAZINE_SIZE - 1) * segment_gap
    bar_width, bar_height = round(34 * unit), max(3, round(4 * unit))
    bar_x = cx - bar_width // 2
    bar_y = body_rect.top - round(8 * unit)
    ammo_y = bar_y - segment_height - round(4 * unit)
    name_rect = name_surface.get_rect(midbottom=(cx, ammo_y - round(3 * unit)))
    label_width = max(segments_width, bar_width, name_rect.width) + round(8 * unit)
    label_top = name_rect.top - round(2 * unit)
    label_height = bar_y + bar_height - label_top + round(2 * unit)
    label_surface = pygame.Surface(
        (label_width, label_height), pygame.SRCALPHA,
    )
    pygame.draw.rect(
        label_surface, (8, 13, 28, 175),
        label_surface.get_rect(), border_radius=max(3, round(4 * unit)),
    )
    pygame.draw.rect(
        label_surface, (*color, 95),
        label_surface.get_rect(), width=max(1, round(unit)),
        border_radius=max(3, round(4 * unit)),
    )
    screen.blit(
        label_surface,
        (cx - label_width // 2, label_top),
    )
    screen.blit(name_surface, name_rect)

    reload_progress = (
        1 - reload_time / reload_duration
        if reloading and reload_duration > 0 else 0.0
    )
    segments_x = cx - segments_width // 2
    for index in range(MAGAZINE_SIZE):
        segment = pygame.Rect(
            segments_x + index * (segment_width + segment_gap),
            ammo_y,
            segment_width,
            segment_height,
        )
        pygame.draw.rect(screen, (19, 30, 43), segment, border_radius=max(1, segment_height // 2))
        fill = (
            reload_progress * MAGAZINE_SIZE - index
            if reloading else ammo - index
        )
        fill_width = round(segment_width * max(0.0, min(1.0, fill)))
        if fill_width:
            pygame.draw.rect(
                screen, (231, 255, 249),
                (segment.x, segment.y, fill_width, segment.height),
                border_radius=max(1, segment.height // 2),
            )
    pygame.draw.rect(
        screen, (15, 21, 34), (bar_x, bar_y, bar_width, bar_height),
        border_radius=max(1, bar_height // 2),
    )
    hp_ratio = max(0.0, min(1.0, hp / max_hp))
    if hp_ratio:
        hp_color = color
        pygame.draw.rect(
            screen, hp_color,
            (bar_x, bar_y, round(bar_width * hp_ratio), bar_height),
            border_radius=max(1, bar_height // 2),
        )


def draw_projectile(screen, x, y, color, vx=0.0, vy=0.0):
    """Draw a glowing energy bolt with a short motion trail."""
    ix, iy = int(x), int(y)
    length = math.hypot(vx, vy)
    if length > 1:
        trail_length = min(24, max(9, length * 0.035))
        tail = (ix - vx / length * trail_length, iy - vy / length * trail_length)
        dim_color = tuple(channel // 3 for channel in color)
        draw_aa_line(screen, dim_color, tail, (ix, iy), 7)
        draw_aa_line(
            screen, tuple(channel * 3 // 4 for channel in color),
            tail, (ix, iy), 3,
        )
    glow = _make_glow(tuple(color), PROJECTILE_RADIUS, 255)
    screen.blit(glow, glow.get_rect(center=(ix, iy)))
    
    # Ядро снаряда
    draw_aa_circle(screen, (255, 255, 255), (ix, iy), PROJECTILE_RADIUS - 2)
    draw_aa_circle(screen, color, (ix, iy), PROJECTILE_RADIUS - 1, 2)


@lru_cache(maxsize=1)
def _make_block_field_surface():
    return pygame.Surface((WIDTH, HEIGHT), pygame.SRCALPHA)


def draw_block_fields(screen, fields):
    if not fields:
        return
    overlay = _make_block_field_surface()
    overlay.fill((0, 0, 0, 0))
    for field in fields:
        center = (round(field["x"]), round(field["y"]))
        radius = round(field["radius"])
        alpha = round(22 + 28 * min(1.0, field["remaining"] / 1.5))
        pygame.draw.circle(overlay, (*field["color"], alpha), center, radius)
        pygame.draw.circle(
            overlay, (*field["color"], min(180, alpha * 4)),
            center, radius, max(2, round(radius * 0.025)),
        )
    screen.blit(overlay, (0, 0))


def draw_upgrade_art(surface, rect, upgrade_id, color):
    """Paint a compact, effect-specific neon illustration for an upgrade card."""
    x, y = rect.center
    left, top, right, bottom = rect.left, rect.top, rect.right, rect.bottom
    width, height = rect.size
    muted = (70, 91, 129)
    pale = (227, 250, 255)
    pygame.draw.rect(surface, (9, 14, 34), rect, border_radius=10)
    pygame.draw.rect(surface, (35, 49, 83), rect, 1, border_radius=10)
    halo = pygame.Surface(rect.size, pygame.SRCALPHA)
    for radius, alpha in ((38, 8), (28, 10), (18, 14)):
        pygame.draw.circle(halo, (*color, alpha), (width // 2, height // 2), radius)
    surface.blit(halo, rect.topleft)
    for grid_y in range(top + 10, bottom - 8, 14):
        draw_aa_line(surface, (22, 32, 59), (left + 10, grid_y), (right - 10, grid_y))
    for corner_x in (left + 7, right - 7):
        for corner_y in (top + 7, bottom - 7):
            pygame.draw.circle(surface, color, (corner_x, corner_y), 2)
    draw_aa_line(
        surface, tuple(channel // 2 for channel in color),
        (left + 10, bottom - 8), (right - 10, bottom - 8),
    )

    def bullet(center, radius=7, direction=(1, 0)):
        bx, by = center
        dx, dy = direction
        length = math.hypot(dx, dy) or 1
        tail = (round(bx - dx / length * radius * 2), round(by - dy / length * radius * 2))
        draw_aa_line(surface, muted, tail, center, max(2, radius // 2))
        draw_aa_circle(surface, color, center, radius)
        draw_aa_circle(surface, pale, center, max(1, radius // 3))

    def shield(center, scale=1):
        sx, sy = center
        points = [
            (sx, sy - 30 * scale), (sx + 24 * scale, sy - 20 * scale),
            (sx + 20 * scale, sy + 8 * scale), (sx, sy + 29 * scale),
            (sx - 20 * scale, sy + 8 * scale), (sx - 24 * scale, sy - 20 * scale),
        ]
        pygame.gfxdraw.aapolygon(surface, points, color)
        inner = [(sx, sy - 20 * scale), (sx + 15 * scale, sy - 13 * scale),
                 (sx + 12 * scale, sy + 6 * scale), (sx, sy + 20 * scale),
                 (sx - 12 * scale, sy + 6 * scale), (sx - 15 * scale, sy - 13 * scale)]
        pygame.gfxdraw.filled_polygon(surface, inner, (26, 38, 68))
        pygame.gfxdraw.aapolygon(surface, inner, pale)

    def trajectory(points):
        for start, end in zip(points, points[1:]):
            draw_aa_line(surface, muted, start, end, 2)
        for point in points[1:-1]:
            draw_aa_circle(surface, color, point, 3)
        if points:
            bullet(points[-1], 6)

    if upgrade_id in {"power_shot", "fast_shot", "acceleration", "stable_shot"}:
        speed = 2 if upgrade_id in {"fast_shot", "acceleration"} else 1
        barrel_y = y + (12 if upgrade_id == "stable_shot" else 0)
        draw_aa_line(surface, (35, 48, 76), (x - 61, barrel_y), (x - 14, barrel_y), 16)
        draw_aa_line(surface, color, (x - 52, barrel_y), (x - 16, barrel_y), 4)
        bullet((x + 25, barrel_y), 13 if upgrade_id == "power_shot" else 8,
               direction=(speed, 0))
        for offset in range(3):
            draw_aa_line(surface, muted, (x + 3 + offset * 5, barrel_y - 19 - offset * 7),
                         (x + 17 + offset * 5, barrel_y - 19 - offset * 7), 2)
        if upgrade_id == "stable_shot":
            shield((x, y + 33), 0.55)
    elif upgrade_id in {"armor", "tank"}:
        shield((x, y), 1.0 if upgrade_id == "armor" else 1.18)
        if upgrade_id == "tank":
            for dx in (-33, 33):
                draw_aa_line(surface, color, (x + dx, y + 18), (x + dx, y - 18), 4)
    elif upgrade_id in {
            "reinforced_block", "quick_block", "reflective_block",
            "repulse_block", "defender", "echo_block", "emp_block",
            "empower_block", "resonance", "implosion", "supremacy",
            "radar_shot", "shield_dash", "silence", "static_field",
            "update_block", "saw_block", "shields_up", "supernova",
            "tactical_reload", "teleport_block"}:
        shield((x, y), 1.0 if upgrade_id != "repulse_block" else 1.18)
        if upgrade_id in {"quick_block", "defender", "update_block"}:
            pygame.draw.arc(
                surface, pale, pygame.Rect(x - 37, y - 37, 74, 74),
                math.pi * 0.15, math.pi * 1.65, 3,
            )
            draw_aa_line(surface, color, (x + 24, y - 27), (x + 36, y - 25), 3)
        elif upgrade_id in {"reflective_block", "echo_block", "shields_up"}:
            bullet((x + 37, y), 7, direction=(-1, 0))
            draw_aa_line(surface, pale, (x + 24, y - 12), (x + 14, y), 2)
            draw_aa_line(surface, pale, (x + 14, y), (x + 24, y + 12), 2)
        elif upgrade_id in {"repulse_block", "emp_block", "resonance",
                            "implosion", "supremacy", "radar_shot",
                            "shield_dash", "silence", "static_field",
                            "saw_block", "supernova", "tactical_reload",
                            "teleport_block", "empower_block"}:
            for angle in range(0, 360, 90):
                dx, dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                draw_aa_line(
                    surface, color, (x + dx * 27, y + dy * 27),
                    (x + dx * 43, y + dy * 43), 3,
                )
    elif upgrade_id == "double_jump":
        draw_aa_line(surface, muted, (left + 28, bottom - 20), (right - 28, bottom - 20), 2)
        draw_aa_line(surface, color, (x - 37, y + 21), (x - 21, y - 10), 3)
        draw_aa_line(surface, color, (x - 21, y - 10), (x - 4, y - 24), 3)
        draw_aa_line(surface, (110, 159, 220), (x + 6, y + 22), (x + 20, y - 2), 2)
        draw_aa_line(surface, (110, 159, 220), (x + 20, y - 2), (x + 38, y - 18), 2)
        draw_aa_circle(surface, pale, (x - 5, y - 31), 5)
        draw_aa_circle(surface, color, (x + 34, y - 23), 5)
        draw_aa_line(surface, pale, (x + 28, y - 29), (x + 34, y - 23), 2)
        draw_aa_line(surface, pale, (x + 40, y - 29), (x + 34, y - 23), 2)
    elif upgrade_id == "large_health":
        heart = []
        for step in range(48):
            angle = math.tau * step / 48
            heart_x = 16 * math.sin(angle) ** 3
            heart_y = (
                13 * math.cos(angle) - 5 * math.cos(2 * angle)
                - 2 * math.cos(3 * angle) - math.cos(4 * angle)
            )
            heart.append((round(x + heart_x * 1.55), round(y - heart_y * 1.35)))
        pygame.gfxdraw.filled_polygon(surface, heart, color)
        pygame.gfxdraw.aapolygon(surface, heart, pale)
        draw_aa_line(surface, pale, (x, y - 10), (x, y + 15), 2)
        draw_aa_line(surface, pale, (x - 12, y + 2), (x + 12, y + 2), 2)
    elif upgrade_id == "reload":
        draw_aa_line(surface, muted, (x - 27, y), (x + 27, y), 12)
        for dx in (-17, 0, 17):
            pygame.draw.rect(surface, color, (x + dx - 4, y - 12, 8, 23), border_radius=3)
        pygame.draw.arc(surface, pale, pygame.Rect(x - 43, y - 39, 86, 78),
                        math.pi * 0.12, math.pi * 1.88, 2)
        draw_aa_line(surface, pale, (x + 34, y - 31), (x + 43, y - 29), 3)
        draw_aa_line(surface, pale, (x + 34, y - 31), (x + 38, y - 40), 3)
    elif upgrade_id == "poison":
        pygame.draw.rect(surface, (35, 48, 74), (x - 7, y - 35, 14, 12), border_radius=2)
        pygame.draw.rect(surface, (35, 48, 74), (x - 14, y - 23, 28, 48), border_radius=7)
        pygame.draw.rect(surface, color, (x - 10, y + 2, 20, 18), border_radius=5)
        pygame.draw.rect(surface, pale, (x - 4, y - 14, 8, 3), border_radius=1)
        draw_aa_circle(surface, color, (x + 25, y - 23), 3)
        draw_aa_circle(surface, color, (x - 25, y + 20), 3)
    elif upgrade_id in {"timed_detonation", "explosive_bullets"}:
        draw_aa_circle(surface, (39, 51, 78), (x, y + 5), 18)
        draw_aa_circle(surface, color, (x, y + 5), 13, 3)
        fuse_end = (x + 18, y - 20)
        draw_aa_line(surface, pale, (x + 8, y - 9), fuse_end, 3)
        for dx, dy in ((0, -1), (1, 0), (0, 1), (-1, 0)):
            draw_aa_line(surface, GOLD, fuse_end,
                         (fuse_end[0] + dx * 12, fuse_end[1] + dy * 12), 2)
        if upgrade_id == "explosive_bullets":
            for angle in range(0, 360, 45):
                dx, dy = math.cos(math.radians(angle)), math.sin(math.radians(angle))
                draw_aa_line(surface, muted, (x + dx * 25, y + 5 + dy * 25),
                             (x + dx * 38, y + 5 + dy * 38), 2)
    elif upgrade_id in {"ricochet", "barrage_bounce", "trickster"}:
        bounce_count = {"ricochet": 2, "barrage_bounce": 4, "trickster": 3}[upgrade_id]
        floor_y = bottom - 19
        draw_aa_line(surface, muted, (left + 25, floor_y), (right - 25, floor_y), 3)
        points = []
        for bounce in range(bounce_count + 1):
            px = left + 30 + bounce * (width - 60) // bounce_count
            py = y - 23 if bounce % 2 == 0 else y + 12
            points.append((px, py))
        trajectory(points)
        if upgrade_id == "trickster":
            draw_aa_circle(surface, GOLD, points[-1], 13, 2)
    else:
        bullet((x, y), 10)


# --- ОСНОВНОЙ ЦИКЛ ---

def run_client(host="127.0.0.1", port=9999, name="player", color=None,
               eyes_style=0, mouth_style=0, weapon_style=0):
    server_addr = (host, port)
    pygame.init()
    ensure_fullscreen()
    pygame.display.set_caption(f"Shuffling — {name}")
    pygame.mouse.set_visible(False)
    clock = pygame.time.Clock()
    screen = create_canvas()
    scene = pygame.Surface((WIDTH, HEIGHT)).convert()
    font = pygame.font.SysFont("segoe ui", 18)
    card_font = pygame.font.SysFont("segoe ui", 16)
    card_title_font = pygame.font.SysFont("segoe ui", 21, bold=True)
    title_font = pygame.font.SysFont("segoe ui", 30, bold=True)
    current_map = get_map("classic")
    platforms = current_map.platforms
    selected_color = tuple(color or NET_COLORS[0])
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.setblocking(False)
    join_payload = json.dumps({
        "type": MSG_JOIN, "name": name, "color": list(selected_color),
        "eyes_style": eyes_style, "mouth_style": mouth_style,
        "weapon_style": weapon_style,
    }).encode("utf-8")
    my_id = None
    players = {}
    projectiles = {}
    block_fields = []
    last_shot_time = 0.0
    last_shot_position = None
    next_join_time = 0.0
    last_state_time = time.monotonic()
    phase = "connecting"
    particles = ParticleSystem()
    player_trail_times = {}
    shake_until = 0.0
    shake_duration = 0.0
    shake_strength = 0.0
    camera_offset = (0, 0)
    frame_dt = 1.0 / FPS
    winner_id = None
    match_winner_id = None
    host_id = None
    upgrade_choices = []
    upgrade_selected = True
    pending_upgrade = None
    last_upgrade_sent = 0.0
    start_requested = False
    last_start_sent = 0.0
    profile_notice = ""
    profile_notice_until = 0.0
    lobby_panel = pygame.Rect(WIDTH // 2 - 330, 145, 660, 495)
    lobby_start_rect = pygame.Rect(WIDTH // 2 - 140, 570, 280, 54)
    lobby_swatches = [
        pygame.Rect(WIDTH // 2 - 188 + index * 64, 481, 42, 42)
        for index in range(len(NET_COLORS))
    ]
    card_rects = [
        pygame.Rect(WIDTH // 2 - 445 + index * 300, HEIGHT // 2 - 230, 280, 460)
        for index in range(3)
    ]
    error_message = None
    quit_requested = False
    running = True
    try:
        while running:
            frame_dt = min(clock.tick(FPS) / 1000.0, 0.05)
            now = time.monotonic()
            if now < shake_until:
                remaining = (shake_until - now) / max(0.001, shake_duration)
                magnitude = shake_strength * max(0.0, min(1.0, remaining))
                camera_offset = (
                    round(random.uniform(-magnitude, magnitude)),
                    round(random.uniform(-magnitude, magnitude)),
                )
            else:
                camera_offset = (0, 0)
            if my_id is None:
                if now >= next_join_time:
                    try:
                        sock.sendto(join_payload, server_addr)
                    except OSError as error:
                        error_message = f"Не удалось подключиться: {error}"
                        running = False
                    next_join_time = now + NET_JOIN_RETRY
                if now - last_state_time > 12.0:
                    error_message = "Нет ответа от сервера. Проверьте адрес и порт."
                    running = False
            elif now - last_state_time > 8.0:
                error_message = "Потеряно соединение с сервером."
                running = False

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    quit_requested = True
                    running = False
                elif event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                    running = False
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if phase == "waiting":
                        mouse_position = to_canvas_position(event.pos)
                        if my_id == host_id and len(players) >= 2 and lobby_start_rect.collidepoint(mouse_position):
                            start_requested = True
                            last_start_sent = 0.0
                        elif my_id is not None:
                            for index, rect in enumerate(lobby_swatches):
                                if rect.collidepoint(mouse_position):
                                    selected_color = NET_COLORS[index]
                                    try:
                                        sock.sendto(json.dumps({
                                            "type": MSG_PROFILE,
                                            "name": name,
                                            "color": list(selected_color),
                                            "eyes_style": eyes_style,
                                            "mouth_style": mouth_style,
                                            "weapon_style": weapon_style,
                                        }).encode("utf-8"), server_addr)
                                    except OSError as error:
                                        profile_notice = f"Не удалось изменить цвет: {error}"
                                        profile_notice_until = now + 3.0
                                    break
                    elif (phase == "draft" and not upgrade_selected
                            and pending_upgrade is None):
                        for index, rect in enumerate(card_rects[:len(upgrade_choices)]):
                            if rect.collidepoint(mouse_position):
                                pending_upgrade = upgrade_choices[index]["id"]
                                break
                    elif (phase == "playing" and my_id in players
                          and now - last_shot_time >= get_shoot_cooldown(
                              players[my_id].upgrades,
                          )
                          and not players[my_id].reloading
                          and players[my_id].ammo > 0):
                        me = players.get(my_id)
                        if me is not None and me.alive:
                            px, py = me.render_pos(now)
                            mouse_x, mouse_y = mouse_canvas_position()
                            mx = mouse_x - camera_offset[0]
                            my = mouse_y - camera_offset[1]
                            dx, dy = mx - px, my - py
                            length = math.hypot(dx, dy)
                            if length > 1e-6:
                                try:
                                    sock.sendto(json.dumps({
                                        "type": MSG_SHOOT,
                                        "dx": dx / length, "dy": dy / length,
                                    }).encode("utf-8"), server_addr)
                                    last_shot_time = now
                                    last_shot_position = (round(px), round(py))
                                    shake_strength = 2.0
                                    shake_duration = 0.09
                                    shake_until = now + shake_duration
                                except OSError as error:
                                    print(f"[CLIENT] shoot send error: {error}")
                elif (event.type == pygame.KEYDOWN and phase == "draft"
                      and not upgrade_selected and pending_upgrade is None):
                    if pygame.K_1 <= event.key <= pygame.K_3:
                        choice_index = event.key - pygame.K_1
                        if choice_index < len(upgrade_choices):
                            pending_upgrade = upgrade_choices[choice_index]["id"]

            if pending_upgrade is not None and now - last_upgrade_sent >= 0.5:
                try:
                    sock.sendto(json.dumps({
                        "type": MSG_UPGRADE, "upgrade": pending_upgrade,
                    }).encode("utf-8"), server_addr)
                    last_upgrade_sent = now
                except OSError as error:
                    print(f"[CLIENT] upgrade send error: {error}")
            if (start_requested and my_id == host_id and phase == "waiting"
                    and len(players) >= 2 and now - last_start_sent >= 0.5):
                try:
                    sock.sendto(json.dumps({"type": MSG_START}).encode("utf-8"), server_addr)
                    last_start_sent = now
                except OSError as error:
                    print(f"[CLIENT] start send error: {error}")

            keys = pygame.key.get_pressed()
            dx = int(keys[pygame.K_d]) - int(keys[pygame.K_a])
            jump = bool(keys[pygame.K_SPACE])
            block = bool(pygame.mouse.get_pressed()[2]) and phase == "playing"
            facing = 1
            me = players.get(my_id)
            if me is not None:
                px, _ = me.render_pos(now)
                facing = (
                    1 if mouse_canvas_position()[0] - camera_offset[0] >= px else -1
                )
            if my_id is not None:
                try:
                    sock.sendto(json.dumps({
                        "type": MSG_INPUT, "dx": dx, "jump": jump,
                        "block": block, "facing": facing,
                    }).encode("utf-8"), server_addr)
                except OSError as error:
                    print(f"[CLIENT] input send error: {error}")

            while True:
                try:
                    data, address = sock.recvfrom(BUFFER_SIZE)
                except BlockingIOError:
                    break
                except OSError as error:
                    print(f"[CLIENT] receive error: {error}")
                    break
                if address != server_addr:
                    continue
                try:
                    message = json.loads(data.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                if not isinstance(message, dict):
                    continue
                if message.get("type") == MSG_REJECT:
                    reason = message.get("reason")
                    if reason == "color_taken" and my_id is None:
                        available = [
                            tuple(rgb) for rgb in message.get("available_colors", [])
                            if isinstance(rgb, list) and len(rgb) == 3
                        ]
                        if available:
                            selected_color = available[0]
                            join_payload = json.dumps({
                                "type": MSG_JOIN, "name": name,
                                "color": list(selected_color),
                                "eyes_style": eyes_style,
                                "mouth_style": mouth_style,
                                "weapon_style": weapon_style,
                            }).encode("utf-8")
                            profile_notice = "Этот цвет уже выбран — назначен свободный цвет."
                            profile_notice_until = now + 4.0
                            next_join_time = now + 0.2
                        else:
                            error_message = "Нет свободных цветов на сервере."
                            running = False
                    elif reason == "color_taken":
                        profile_notice = "Этот цвет уже занят другим игроком."
                        profile_notice_until = now + 3.0
                    elif reason == "game_started":
                        error_message = "Матч уже начался. Подключиться можно в следующем лобби."
                        running = False
                    elif reason == "invalid_appearance":
                        error_message = "Сервер отклонил параметры внешнего вида игрока."
                        running = False
                    else:
                        error_message = "На сервере нет свободных мест (максимум 4)."
                        running = False
                    continue
                if message.get("type") == MSG_WELCOME:
                    received_id = message.get("id")
                    if isinstance(received_id, int) and not isinstance(received_id, bool):
                        my_id = received_id
                        assigned_color = message.get("color")
                        if isinstance(assigned_color, list) and len(assigned_color) == 3:
                            selected_color = tuple(assigned_color)
                        last_state_time = now
                elif message.get("type") == MSG_STATE:
                    try:
                        previous_phase = phase
                        phase = message["phase"]
                        winner_id = message.get("winner_id")
                        match_winner_id = message.get("match_winner_id")
                        host_id = message.get("host_id")
                        current_map = get_map(message["map_id"])
                        platforms = current_map.platforms
                        incoming_ids = set()
                        for entry in message["players"]:
                            player_id = int(entry["id"])
                            x, y = float(entry["x"]), float(entry["y"])
                            color = tuple(entry["color"])
                            facing = int(entry["facing"])
                            on_ground = bool(entry["on_ground"])
                            player_name = str(entry["name"])
                            hp = int(entry["hp"])
                            alive = bool(entry["alive"])
                            score = int(entry["score"])
                            upgrades = dict(entry["upgrades"])
                            ammo = int(entry["ammo"])
                            reloading = bool(entry["reloading"])
                            reload_time = float(entry["reload_time"])
                            reload_duration = float(entry["reload_duration"])
                            eyes_style = int(entry["eyes_style"])
                            mouth_style = int(entry["mouth_style"])
                            weapon_style = int(entry["weapon_style"])
                            round_streak = int(entry["round_streak"])
                            score_squares = int(entry["score_squares"])
                            block_active = bool(entry["block_active"])
                            block_ready = bool(entry["block_ready"])
                            vx, vy = float(entry["vx"]), float(entry["vy"])
                            if not math.isfinite(x) or not math.isfinite(y):
                                continue
                            incoming_ids.add(player_id)
                            remote = players.get(player_id)
                            if remote is None:
                                players[player_id] = RemotePlayer(
                                    player_id, x, y, color, facing, on_ground, now,
                                    player_name, hp, alive, score, upgrades,
                                    ammo, reloading, reload_time, reload_duration,
                                    eyes_style, mouth_style, weapon_style,
                                    round_streak,
                                    score_squares,
                                    block_active,
                                    block_ready,
                                )
                            else:
                                if (phase == previous_phase == "playing"
                                        and remote.alive and hp < remote.hp):
                                    particles.impact(x, y, color)
                                    remote.hurt_at = now
                                    if player_id == my_id:
                                        shake_strength = 6.0
                                        shake_duration = 0.24
                                        shake_until = now + shake_duration
                                remote.push_snapshot(
                                    x, y, color, facing, on_ground, now,
                                    player_name, hp, alive, score, upgrades,
                                    vx, vy, ammo, reloading, reload_time,
                                    reload_duration,
                                    eyes_style, mouth_style, weapon_style,
                                    round_streak,
                                    score_squares,
                                    block_active, block_ready,
                                )
                            if player_id == my_id:
                                selected_color = color
                                upgrade_choices = list(entry["upgrade_choices"])
                                upgrade_selected = bool(entry["upgrade_selected"])
                                if upgrade_selected:
                                    pending_upgrade = None
                        for player_id in list(players):
                            if player_id not in incoming_ids:
                                del players[player_id]

                        incoming_projectiles = set()
                        for entry in message["projectiles"]:
                            projectile_id = int(entry["id"])
                            incoming_projectiles.add(projectile_id)
                            projectile = projectiles.get(projectile_id)
                            values = (
                                float(entry["x"]), float(entry["y"]),
                                float(entry["vx"]), float(entry["vy"]),
                            )
                            if not all(math.isfinite(value) for value in values):
                                continue
                            gravity = float(entry["gravity"])
                            if not math.isfinite(gravity):
                                continue
                            if projectile is None:
                                projectiles[projectile_id] = RemoteProjectile(
                                    projectile_id, *values, tuple(entry["color"]),
                                    entry["effect"], gravity, now,
                                )
                            else:
                                projectile.push_snapshot(
                                    *values, tuple(entry["color"]),
                                    entry["effect"], gravity, now,
                                )
                        for projectile_id in list(projectiles):
                            if projectile_id not in incoming_projectiles:
                                if phase == previous_phase == "playing":
                                    projectile = projectiles[projectile_id]
                                    x, y = projectile.render_pos(now)
                                    if projectile.effect == "explosion":
                                        count, speed, size = 26, 250, 11
                                    elif projectile.effect == "poison":
                                        count, speed, size = 14, 170, 6
                                    else:
                                        count, speed, size = 7, 130, 4
                                    particles.impact(x, y, projectile.color)
                                del projectiles[projectile_id]
                        block_fields = []
                        for field in message.get("block_fields", []):
                            field_x, field_y, radius, remaining = (
                                float(field["x"]), float(field["y"]),
                                float(field["radius"]), float(field["remaining"]),
                            )
                            field_color = tuple(field["color"])
                            if (len(field_color) == 3
                                    and all(
                                        isinstance(channel, int)
                                        and not isinstance(channel, bool)
                                        and 0 <= channel <= 255
                                        for channel in field_color
                                    )
                                    and all(math.isfinite(value) for value in (
                                        field_x, field_y, radius, remaining,
                                    ))):
                                block_fields.append({
                                    "x": field_x, "y": field_y,
                                    "radius": radius, "remaining": remaining,
                                    "color": field_color,
                                })
                        last_state_time = now
                        if phase != previous_phase:
                            pending_upgrade = None
                            last_upgrade_sent = 0.0
                            start_requested = False
                    except (KeyError, TypeError, ValueError, OverflowError) as error:
                        print(f"[CLIENT] invalid state packet: {error}")

            screen.fill((5, 4, 18))
            draw_arcade_backdrop(
                scene, now, animate=False,
            )
            draw_platforms(
                scene, platforms, current_map.platform_color,
                current_map.platform_top_color,
            )
            draw_dynamic_lighting(
                scene, players, projectiles, now, last_shot_time,
                shot_position=last_shot_position,
            )
            draw_platform_reflections(scene, platforms, players, projectiles, now)
            draw_block_fields(scene, block_fields)
            for player_id, remote in players.items():
                x, y = remote.render_pos(now)
                if remote.alive and (abs(remote.vx) > 25 or not remote.on_ground):
                    if now - player_trail_times.get(player_id, 0.0) >= 0.065:
                        trail_x = x - (10 if remote.vx > 0 else -10)
                        particles.burst(
                            trail_x, y + 12, remote.color,
                            count=2, speed=38, size=2.5,
                        )
                        player_trail_times[player_id] = now
                draw_player(
                    scene, x, y, remote.color, remote.facing,
                    remote.name, remote.hp, remote.alive, font,
                    now, remote.vx, remote.vy, remote.on_ground, player_id,
                    aim_target=(
                        mouse_canvas_position()[0] - camera_offset[0],
                        mouse_canvas_position()[1] - camera_offset[1],
                    ) if player_id == my_id else None,
                    recoil=max(0.0, 1.0 - (now - last_shot_time) / 0.12)
                    if player_id == my_id else 0.0,
                    landed_at=remote.landed_at,
                    max_hp=get_max_health(remote.upgrades),
                    ammo=remote.ammo,
                    reloading=remote.reloading,
                    reload_time=remote.reload_time,
                    reload_duration=remote.reload_duration,
                    eyes_style=remote.eyes_style,
                    mouth_style=remote.mouth_style,
                    weapon_style=remote.weapon_style,
                    hurt_at=remote.hurt_at,
                    render_scale=1.25,
                    blocking=remote.block_active,
                    block_ready=remote.block_ready,
                )
            for projectile in projectiles.values():
                x, y = projectile.render_pos(now)
                draw_projectile(scene, x, y, projectile.color, projectile.vx, projectile.vy)
            particles.update_and_draw(scene, frame_dt)
            screen.blit(scene, camera_offset)
            draw_ambient_grain(screen, now)

            # Отрисовка UI (упрощенная)
            if players and phase != "waiting":
                draw_round_scoreboard(screen, players)
            if phase == "draft":
                local_player = players.get(my_id)
                if (local_player is not None and winner_id != my_id
                        and not upgrade_selected and upgrade_choices):
                    for index, card in enumerate(upgrade_choices[:3]):
                        rect = card_rects[index]
                        rarity_colors = {
                            "Обычная": CYAN,
                            "Необычная": CORAL,
                            "Редкая": GOLD,
                        }
                        rarity = card["rarity"]
                        border_color = rarity_colors[rarity]
                        draw_panel(screen, rect, fill=(11, 20, 35), border=border_color, radius=14)
                        draw_aa_line(
                            screen, border_color, (rect.x + 15, rect.bottom - 12),
                            (rect.right - 15, rect.bottom - 12), 2,
                        )
                        title = card_title_font.render(
                            f"{index + 1:02d} / {card['name']}",
                            True, (242, 247, 255),
                        )
                        if title.get_width() > rect.width - 32:
                            title = pygame.transform.smoothscale(
                                title, (rect.width - 32, title.get_height()),
                            )
                        rarity_label = card_font.render(
                            rarity.upper(), True, rarity_colors[rarity],
                        )
                        description_lines = _wrap_text(
                            card_font, card["description"], rect.width - 32,
                        )
                        stats_lines = _wrap_text(
                            card_font, card.get("stats", ""), rect.width - 32,
                        )
                        level_text = font.render(
                            f"Уровень {card['level']} → {card['level'] + 1}",
                            True, (104, 224, 226),
                        )
                        screen.blit(title, (rect.x + 16, rect.y + 16))
                        screen.blit(
                            rarity_label,
                            (rect.x + 16, rect.y + 43),
                        )
                        draw_upgrade_art(
                            screen,
                            pygame.Rect(rect.x + 16, rect.y + 68, rect.width - 32, 112),
                            card["id"],
                            border_color,
                        )
                        draw_aa_line(
                            screen, (49, 69, 102),
                            (rect.x + 16, rect.y + 194),
                            (rect.right - 16, rect.y + 194),
                        )
                        for line_index, line in enumerate(description_lines[:3]):
                            screen.blit(
                                card_font.render(line, True, (194, 207, 225)),
                                (rect.x + 16, rect.y + 207 + line_index * 20),
                            )
                        stats_top = rect.y + 278
                        for line_index, line in enumerate(stats_lines[:3]):
                            screen.blit(
                                card_font.render(line, True, (143, 166, 194)),
                                (rect.x + 16, stats_top + line_index * 20),
                            )
                        screen.blit(level_text, (rect.x + 16, rect.bottom - 42))

            if phase == "match_over" or (
                    phase == "round_over" and winner_id is not None):
                champion_id = match_winner_id if phase == "match_over" else winner_id
                champion = players.get(champion_id)
                draw_result_icon(
                    screen, (WIDTH // 2, HEIGHT // 2),
                    champion.color if champion is not None else GOLD, "trophy",
                )
            elif phase == "draft" and my_id == winner_id:
                local_player = players.get(my_id)
                draw_result_icon(
                    screen, (WIDTH // 2, HEIGHT // 2),
                    local_player.color if local_player is not None else GOLD, "trophy",
                )
            elif phase == "draft" and upgrade_selected:
                draw_result_icon(
                    screen, (WIDTH // 2, HEIGHT // 2), CYAN, "check",
                )

            if phase == "waiting":
                draw_panel(screen, lobby_panel, fill=(10, 17, 31), border=(68, 232, 231), radius=20)
                lobby_title = title_font.render("АРЕНА · ЛОББИ", True, (235, 250, 255))
                screen.blit(lobby_title, lobby_title.get_rect(
                    center=(WIDTH // 2, lobby_panel.y + 48),
                ))
                lobby_subtitle = card_font.render(
                    "Соберите друзей · выберите цвета · дождитесь старта хоста",
                    True, (133, 179, 204),
                )
                screen.blit(lobby_subtitle, lobby_subtitle.get_rect(
                    center=(WIDTH // 2, lobby_panel.y + 82),
                ))
                for index, remote in enumerate(players.values()):
                    row_y = lobby_panel.y + 115 + index * 48
                    row_rect = pygame.Rect(lobby_panel.x + 42, row_y, 576, 44)
                    pygame.draw.rect(screen, (14, 26, 43), row_rect, border_radius=10)
                    pygame.draw.rect(screen, (39, 76, 98), row_rect, 1, border_radius=10)
                    draw_aa_circle(screen, remote.color, (row_rect.x + 31, row_rect.centery), 13)
                    draw_aa_circle(screen, (255, 255, 255),
                                   (row_rect.x + 31, row_rect.centery), 16, 2)
                    player_label = font.render(remote.name, True, (235, 244, 252))
                    screen.blit(player_label, (row_rect.x + 62, row_rect.y + 15))
                    role = "ХОСТ" if remote.pid == host_id else "ИГРОК"
                    role_color = (255, 132, 112) if remote.pid == host_id else (104, 201, 211)
                    role_label = card_font.render(role, True, role_color)
                    screen.blit(role_label, role_label.get_rect(
                        midright=(row_rect.right - 18, row_rect.centery),
                    ))
                palette_label = card_font.render(
                    "ВАШ ЦВЕТ — кликните, чтобы выбрать другой",
                    True, (133, 179, 204),
                )
                screen.blit(palette_label, palette_label.get_rect(
                    center=(WIDTH // 2, lobby_panel.y + 322),
                ))
                other_colors = {
                    remote.color for player_id, remote in players.items()
                    if player_id != my_id
                }
                for index, rect in enumerate(lobby_swatches):
                    palette_color = NET_COLORS[index]
                    is_selected = palette_color == selected_color
                    is_taken = palette_color in other_colors
                    draw_color_orb(
                        screen, rect.center, palette_color, 19, selected=is_selected,
                    )
                    if is_taken:
                        draw_aa_line(screen, (40, 35, 47),
                                     (rect.left + 8, rect.bottom - 8),
                                     (rect.right - 8, rect.top + 8), 4)
                if my_id == host_id:
                    button_color = (28, 135, 132) if len(players) >= 2 else (43, 55, 72)
                    pygame.draw.rect(screen, button_color, lobby_start_rect, border_radius=10)
                    pygame.draw.rect(screen, (68, 232, 231), lobby_start_rect, 2, border_radius=10)
                    button_text = "ЗАПУСТИТЬ МАТЧ" if len(players) >= 2 else "ЖДЁМ ИГРОКОВ..."
                    button_label = font.render(button_text, True, (255, 255, 245))
                    screen.blit(button_label, button_label.get_rect(center=lobby_start_rect.center))
                else:
                    waiting_host = "Хост запустит матч, когда все будут готовы"
                    if host_id in players:
                        waiting_host = f"Ожидание старта от {players[host_id].name}"
                    waiting_label = card_font.render(waiting_host, True, (206, 211, 226))
                    screen.blit(waiting_label, waiting_label.get_rect(
                        center=(WIDTH // 2, lobby_start_rect.centery),
                    ))
                if profile_notice and now < profile_notice_until:
                    toast = card_font.render(profile_notice, True, (255, 209, 145))
                    screen.blit(toast, toast.get_rect(
                        center=(WIDTH // 2, lobby_panel.bottom - 94),
                    ))
                    
            hint = font.render(
                "A/D — движение, Space — прыжок, ЛКМ — выстрел, ПКМ — блок, Esc — выход",
                True, (119, 154, 177),
            )
            screen.blit(hint, (20, HEIGHT - 34))
            
            if error_message:
                error = font.render(error_message, True, (255, 100, 100))
                screen.blit(error, error.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 40)))
                
            draw_bottom_scrim(screen)
            if my_id is not None:
                draw_crosshair(screen, mouse_canvas_position())
                
            present(screen)
    finally:
        if my_id is not None:
            try:
                sock.sendto(json.dumps({"type": MSG_LEAVE}).encode("utf-8"), server_addr)
            except OSError:
                pass
        sock.close()
        pygame.mouse.set_visible(True)
        
    if error_message and not quit_requested:
        while True:
            dismissed = False
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    quit_requested = True
                    dismissed = True
                elif event.type == pygame.KEYDOWN:
                    dismissed = True
            if dismissed:
                break
            screen.fill(current_map.background)
            message = font.render(error_message, True, (255, 120, 120))
            screen.blit(message, message.get_rect(center=(WIDTH // 2, HEIGHT // 2 - 15)))
            hint = font.render("Нажмите любую клавишу для возврата", True, (220, 220, 220))
            screen.blit(hint, hint.get_rect(center=(WIDTH // 2, HEIGHT // 2 + 25)))
            present(screen)
            clock.tick(FPS)
    return "__quit__" if quit_requested else error_message


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=9999)
    parser.add_argument("--name", default="player")
    parser.add_argument("--color", type=int, choices=range(len(NET_COLORS)), default=0)
    args = parser.parse_args()

    run_client(args.host, args.port, args.name, NET_COLORS[args.color])


if __name__ == "__main__":
    main()