# client/main_menu.py
"""Главное меню и ввод адреса сетевого сервера."""

import math
import pygame

from shared.config import (
    WIDTH, HEIGHT, FPS, UI_TEXT, NET_COLORS,
)
from client.ui import (
    draw_aa_circle, draw_aa_line, draw_arcade_backdrop, draw_panel,
    draw_color_orb, draw_smooth_panel,
)
from client.client import draw_player
from client.display import mouse_canvas_position, present, to_canvas_position


def _paint_menu_icon(surface, rect, action, color):
    center_x, center_y = rect.center
    scale = 4

    def point(x, y):
        return (
            center_x + round((x - center_x) * scale),
            center_y + round((y - center_y) * scale),
        )

    def line(start, end, width):
        draw_aa_line(surface, color, point(*start), point(*end), width * scale)

    if action == "network":
        points = (
            point(center_x - 25, center_y - 15),
            point(center_x + 25, center_y - 15),
            point(center_x, center_y + 22),
        )
        for start, end in ((points[0], points[2]), (points[1], points[2])):
            draw_aa_line(surface, color, start, end, 4 * scale)
        for point in points:
            draw_aa_circle(surface, (12, 23, 42), point, 10 * scale)
            draw_aa_circle(surface, color, point, 7 * scale)
    elif action == "customize":
        draw_aa_circle(surface, color, point(center_x - 10, center_y - 17), 11 * scale)
        body = pygame.Rect(
            point(center_x - 30, center_y - 1),
            (40 * scale, 30 * scale),
        )
        pygame.draw.ellipse(surface, color, body)
        for index, swatch in enumerate(NET_COLORS[:4]):
            draw_aa_circle(
                surface, swatch,
                point(center_x + 17 + (index % 2) * 14,
                      center_y - 17 + (index // 2) * 14),
                5 * scale,
            )
    else:
        phone = pygame.Rect(point(center_x - 16, center_y - 27),
                            (31 * scale, 54 * scale))
        pygame.draw.rect(
            surface, (17, 28, 47), phone, border_radius=4 * scale,
        )
        pygame.draw.rect(
            surface, color, phone, 2 * scale, border_radius=4 * scale,
        )
        draw_aa_circle(surface, color, point(center_x + 7, center_y), 2 * scale)
        line((center_x + 2, center_y + 34), (center_x + 30, center_y + 34), 4)
        line((center_x + 21, center_y + 25), (center_x + 30, center_y + 34), 4)
        line((center_x + 21, center_y + 43), (center_x + 30, center_y + 34), 4)


def _paint_cosmetic_option(surface, rect, category, option, color):
    center_x, center_y = rect.center
    scale = 3

    def point(x, y):
        return (
            center_x + round((x - center_x) * scale),
            center_y + round((y - center_y) * scale),
        )

    if category == 0:
        if option == 0:
            draw_aa_line(
                surface, (235, 252, 255),
                point(center_x - 14, center_y),
                point(center_x + 14, center_y), 6 * scale,
            )
            draw_aa_line(
                surface, color, point(center_x - 9, center_y - 1),
                point(center_x + 8, center_y - 1), 2 * scale,
            )
        elif option == 1:
            for offset in (-11, 11):
                eye = point(center_x + offset, center_y)
                draw_aa_circle(surface, (235, 252, 255), eye, 5 * scale)
                draw_aa_circle(surface, color, eye, 2 * scale)
        else:
            lens = pygame.Rect(point(center_x - 8, center_y - 8), (16 * scale, 16 * scale))
            pygame.draw.ellipse(surface, (25, 46, 69), lens.inflate(4 * scale, 4 * scale))
            pygame.draw.ellipse(surface, color, lens)
            pygame.draw.ellipse(
                surface, (235, 252, 255),
                pygame.Rect(point(center_x - 4, center_y - 4), (4 * scale, 4 * scale)),
            )
    elif category == 1:
        if option == 0:
            draw_aa_line(
                surface, (235, 252, 255), point(center_x - 12, center_y + 3),
                point(center_x + 12, center_y + 3), 3 * scale,
            )
        elif option == 1:
            points = [
                point(center_x - 12 + index * 2, center_y + 1
                      + round(7 * math.sin(math.pi * index / 12)))
                for index in range(13)
            ]
            for start, end in zip(points, points[1:]):
                draw_aa_line(surface, (235, 252, 255), start, end, 3 * scale)
        else:
            draw_aa_line(
                surface, (90, 110, 139), point(center_x - 11, center_y),
                point(center_x + 11, center_y), 10 * scale,
            )
            for offset in (-5, 0, 5):
                draw_aa_line(
                    surface, color, point(center_x + offset, center_y - 2),
                    point(center_x + offset, center_y + 2), 2 * scale,
                )
    elif option == 0:
        draw_aa_line(
            surface, (90, 110, 139), point(center_x - 20, center_y),
            point(center_x + 12, center_y), 10 * scale,
        )
        draw_aa_line(
            surface, color, point(center_x - 12, center_y),
            point(center_x + 16, center_y), 4 * scale,
        )
        draw_aa_line(
            surface, (90, 110, 139), point(center_x - 5, center_y + 2),
            point(center_x - 2, center_y + 13), 5 * scale,
        )
    elif option == 1:
        draw_aa_line(
            surface, (90, 110, 139), point(center_x - 18, center_y),
            point(center_x + 18, center_y), 12 * scale,
        )
        draw_aa_line(
            surface, color, point(center_x - 14, center_y - 1),
            point(center_x + 18, center_y - 1), 3 * scale,
        )
        draw_aa_circle(
            surface, (225, 250, 255), point(center_x + 21, center_y - 1),
            3 * scale,
        )
    else:
        draw_aa_line(
            surface, (74, 83, 117), point(center_x - 22, center_y),
            point(center_x + 19, center_y), 15 * scale,
        )
        draw_aa_line(
            surface, color, point(center_x - 11, center_y - 1),
            point(center_x + 11, center_y - 1), 5 * scale,
        )
        draw_aa_line(
            surface, (255, 221, 135), point(center_x + 3, center_y + 3),
            point(center_x + 13, center_y + 3), 3 * scale,
        )


def _draw_smooth_art(surface, rect, painter, *args):
    scale = 3
    high_res = pygame.Surface(
        (rect.width * scale, rect.height * scale), pygame.SRCALPHA,
    )
    painter(high_res, high_res.get_rect(), *args)
    smooth = pygame.transform.smoothscale(high_res, rect.size)
    surface.blit(smooth, rect.topleft)


def _draw_menu_icon(surface, rect, action, color):
    art_size = 120
    scale = 4
    high_res = pygame.Surface((art_size * scale, art_size * scale), pygame.SRCALPHA)
    _paint_menu_icon(high_res, high_res.get_rect(), action, color)
    smooth = pygame.transform.smoothscale(high_res, rect.size)
    surface.blit(smooth, rect.topleft)


def _draw_cosmetic_option(surface, rect, category, option, color):
    _draw_smooth_art(surface, rect, _paint_cosmetic_option, category, option, color)


def run_menu(screen, clock, font_button):
    """Возвращает действие выбранной кнопки меню."""
    title_font = pygame.font.SysFont("segoe ui", 76, bold=True)
    buttons = [
        ("network", pygame.Rect(WIDTH // 2 - 180, HEIGHT // 2 - 40, 360, 60),
         "Сетевая игра", (52, 224, 255)),
        ("customize", pygame.Rect(WIDTH // 2 - 180, HEIGHT // 2 + 32, 360, 60),
         "Персонаж", (255, 76, 190)),
        ("quit", pygame.Rect(WIDTH // 2 - 180, HEIGHT // 2 + 104, 360, 60),
         "Выход", (255, 215, 92)),
    ]

    while True:
        clock.tick(FPS)
        now = pygame.time.get_ticks() / 1000.0
        mouse_position = mouse_canvas_position()

        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return "quit"
            if event.type == pygame.KEYDOWN and event.key == pygame.K_ESCAPE:
                return "quit"
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for action, rect, _, _ in buttons:
                    if rect.collidepoint(to_canvas_position(event.pos)):
                        return action

        draw_arcade_backdrop(screen, now)

        title = title_font.render("SHUFFLING", True, (238, 252, 255))
        title_rect = title.get_rect(center=(WIDTH // 2, HEIGHT // 3 - 12))
        draw_panel(
            screen,
            pygame.Rect(WIDTH // 2 - 250, HEIGHT // 3 - 68, 500, 138),
            fill=(8, 15, 29), border=(68, 232, 231), radius=20,
        )
        for offset, color in (((0, 2), (31, 179, 255)), ((0, -1), (255, 76, 211))):
            glow = title_font.render("SHUFFLING", True, color)
            glow.set_alpha(80)
            screen.blit(glow, title_rect.move(*offset))
        screen.blit(title, title_rect)
        subtitle_font = pygame.font.SysFont("segoe ui", 20)
        subtitle = subtitle_font.render("NEON ARENA  /  NETWORK COMBAT", True, (101, 235, 242))
        screen.blit(subtitle, subtitle.get_rect(center=(WIDTH // 2, title_rect.bottom + 14)))

        for action, rect, label, color in buttons:
            hovered = rect.collidepoint(mouse_position)
            draw_smooth_panel(
                screen, rect.inflate(4, 4) if hovered else rect,
                fill=(13, 23, 40), border=color, radius=15,
            )
            _draw_menu_icon(screen, pygame.Rect(rect.x + 32, rect.y + 12, 36, 36),
                            action, color)
            label_surface = font_button.render(label, True, (238, 248, 255))
            screen.blit(
                label_surface,
                label_surface.get_rect(midleft=(rect.x + 92, rect.centery)),
            )

        present(screen)


def run_customize_dialog(screen, clock, font, profile):
    """Позволяет настроить цвет и внешний вид бойца перед сетевой игрой."""
    selected_color = NET_COLORS.index(profile[0]) if profile[0] in NET_COLORS else 0
    selected_eyes, selected_mouth, selected_weapon = profile[1:]
    small_font = pygame.font.SysFont("segoe ui", 20)
    form_panel = pygame.Rect(WIDTH // 2 - 470, 120, 940, 760)
    preview_rect = pygame.Rect(WIDTH // 2 + 34, 170, 370, 270)
    swatches = [
        pygame.Rect(WIDTH // 2 - 204 + index * 80, 486, 52, 52)
        for index in range(len(NET_COLORS))
    ]
    option_rects = [
        tuple(
            pygame.Rect(WIDTH // 2 + 12 + option * 112, 558 + row * 76, 96, 56)
            for option in range(3)
        )
        for row in range(3)
    ]

    while True:
        clock.tick(FPS)
        now = pygame.time.get_ticks() / 1000.0
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                return "__quit__"
            if event.type == pygame.KEYDOWN:
                if event.key == pygame.K_ESCAPE:
                    return None
                if event.key == pygame.K_RETURN:
                    return (
                        NET_COLORS[selected_color],
                        selected_eyes, selected_mouth, selected_weapon,
                    )
                if event.key in (pygame.K_LEFT, pygame.K_RIGHT):
                    selected_color = (
                        selected_color + (1 if event.key == pygame.K_RIGHT else -1)
                    ) % len(NET_COLORS)
            if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                for index, rect in enumerate(swatches):
                    if rect.collidepoint(to_canvas_position(event.pos)):
                        selected_color = index
                for row, pair in enumerate(option_rects):
                    for option, rect in enumerate(pair):
                        if rect.collidepoint(to_canvas_position(event.pos)):
                            if row == 0:
                                selected_eyes = option
                            elif row == 1:
                                selected_mouth = option
                            else:
                                selected_weapon = option

        draw_arcade_backdrop(screen, now)
        draw_panel(screen, form_panel, fill=(8, 15, 29), border=(68, 232, 231), radius=18)
        title = font.render("Кастомизация бойца", True, UI_TEXT)
        screen.blit(title, title.get_rect(center=(WIDTH // 2, form_panel.y + 32)))
        draw_panel(screen, preview_rect, fill=(9, 16, 34), border=NET_COLORS[selected_color], radius=12)
        previous_clip = screen.get_clip()
        gradient_rect = preview_rect.inflate(-4, -4)
        screen.set_clip(gradient_rect)
        gradient_top, gradient_bottom = (10, 17, 36), (26, 15, 43)
        for offset in range(gradient_rect.height):
            amount = offset / max(1, gradient_rect.height - 1)
            gradient_color = tuple(
                round(start + (end - start) * amount)
                for start, end in zip(gradient_top, gradient_bottom)
            )
            pygame.draw.line(
                screen, gradient_color,
                (gradient_rect.left, gradient_rect.top + offset),
                (gradient_rect.right, gradient_rect.top + offset),
            )
        screen.set_clip(previous_clip)
        pygame.draw.rect(
            screen, NET_COLORS[selected_color], preview_rect,
            width=1, border_radius=12,
        )
        preview_label = small_font.render("ПРЕДПРОСМОТР", True, (133, 179, 204))
        screen.blit(
            preview_label,
            preview_label.get_rect(center=(preview_rect.centerx, preview_rect.y + 24)),
        )
        preview_x, preview_y = preview_rect.centerx, preview_rect.centery + 18
        draw_player(
            screen, preview_x, preview_y, NET_COLORS[selected_color], 1,
            "player", 100, True, small_font, now, 0, 0, True, 7,
            aim_target=(preview_x + 95, preview_y - 20),
            eyes_style=selected_eyes, mouth_style=selected_mouth,
            weapon_style=selected_weapon, render_scale=2.5, show_hud=False,
        )

        color_label = small_font.render("ЦВЕТ", True, (101, 181, 197))
        screen.blit(color_label, color_label.get_rect(center=(WIDTH // 2, 472)))
        for index, rect in enumerate(swatches):
            draw_color_orb(
                screen, rect.center, NET_COLORS[index], rect.width // 2,
                selected=index == selected_color,
            )

        categories = ("ГЛАЗА", "РОТ", "ОРУЖИЕ")
        selected_options = (selected_eyes, selected_mouth, selected_weapon)
        for row, category in enumerate(categories):
            y = option_rects[row][0].centery
            label_surface = small_font.render(category, True, (101, 181, 197))
            screen.blit(label_surface, (form_panel.x + 42, y - label_surface.get_height() // 2))
            for option, rect in enumerate(option_rects[row]):
                selected = selected_options[row] == option
                draw_smooth_panel(
                    screen, rect,
                    fill=(15, 41, 55) if selected else (12, 24, 40),
                    border=(68, 232, 231) if selected else (43, 75, 96),
                    radius=9,
                )
                _draw_cosmetic_option(screen, rect, row, option, NET_COLORS[selected_color])

        hint = small_font.render("Enter — сохранить · Esc — назад", True, (139, 179, 200))
        screen.blit(hint, hint.get_rect(center=(WIDTH // 2, 842)))
        present(screen)


def run_connect_dialog(screen, clock, font, default_name="player", profile=None):
    """Запрашивает адрес сервера и ник для подключения."""
    address = ""
    name = default_name[:16] or "player"
    profile = profile or (NET_COLORS[0], 0, 0, 0)
    active_field = "address"
    small_font = pygame.font.SysFont("segoe ui", 16)
    panel = pygame.Rect(WIDTH // 2 - 300, 165, 600, 420)
    address_rect = pygame.Rect(WIDTH // 2 - 250, 280, 290, 48)
    name_rect = pygame.Rect(WIDTH // 2 - 250, 370, 290, 48)
    preview_rect = pygame.Rect(WIDTH // 2 + 75, 260, 170, 170)
    pygame.key.start_text_input()
    try:
        while True:
            clock.tick(FPS)
            now = pygame.time.get_ticks() / 1000.0
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return "__quit__"
                if event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    mouse_position = to_canvas_position(event.pos)
                    if address_rect.collidepoint(mouse_position):
                        active_field = "address"
                    elif name_rect.collidepoint(mouse_position):
                        active_field = "name"
                if event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        return None
                    if event.key == pygame.K_TAB:
                        active_field = "name" if active_field == "address" else "address"
                    elif event.key == pygame.K_BACKSPACE:
                        if active_field == "address":
                            address = address[:-1]
                        else:
                            name = name[:-1]
                    elif event.key == pygame.K_RETURN:
                        return (
                            address.strip() or "127.0.0.1",
                            name.strip() or "player",
                            *profile,
                        )
                elif event.type == pygame.TEXTINPUT:
                    if active_field == "address":
                        address = (address + event.text)[:64]
                    else:
                        name = (name + event.text)[:16]

            draw_arcade_backdrop(screen, now)
            draw_panel(screen, panel, fill=(8, 15, 29), border=(68, 232, 231), radius=18)
            title = font.render("СЕТЕВОЕ ПОДКЛЮЧЕНИЕ", True, UI_TEXT)
            screen.blit(title, title.get_rect(center=(WIDTH // 2, panel.y + 46)))
            draw_panel(screen, preview_rect, fill=(9, 16, 34), border=profile[0], radius=12)
            preview_label = small_font.render("ПРЕДПРОСМОТР", True, (133, 179, 204))
            screen.blit(
                preview_label,
                preview_label.get_rect(center=(preview_rect.centerx, preview_rect.y + 18)),
            )
            preview_x, preview_y = preview_rect.centerx, preview_rect.y + 89
            draw_player(
                screen, preview_x, preview_y, profile[0], 1,
                name.strip() or "player", 100, True, small_font, now,
                math.sin(now * 1.4) * 18, 0, True, 7,
                aim_target=(preview_x + 65, preview_y - 12),
                eyes_style=profile[1], mouth_style=profile[2],
                weapon_style=profile[3], render_scale=1.35, show_hud=False,
            )
            for label, rect, value, placeholder, field_name in (
                ("АДРЕС СЕРВЕРА", address_rect, address, "127.0.0.1", "address"),
                ("НИК", name_rect, name, "player", "name"),
            ):
                label_surface = small_font.render(label, True, (101, 181, 197))
                screen.blit(label_surface, (rect.x, rect.y - 23))
                pygame.draw.rect(screen, (12, 24, 40), rect, border_radius=8)
                pygame.draw.rect(
                    screen, (255, 111, 105) if active_field == field_name else (43, 75, 96),
                    rect, 2, border_radius=9,
                )
                text = font.render(value or placeholder, True,
                                   UI_TEXT if value else (80, 85, 100))
                screen.blit(text, (rect.x + 18, rect.centery - text.get_height() // 2))

            instructions = small_font.render(
                "Enter — подключиться · Esc — назад",
                True, (139, 179, 200),
            )
            screen.blit(instructions, instructions.get_rect(center=(WIDTH // 2, 530)))
            present(screen)
    finally:
        pygame.key.stop_text_input()