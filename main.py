import array
import json
import math
import os
import random
import sys
import time
import pygame

pygame.init()
try:
    pygame.mixer.init(frequency=22050, size=-16, channels=1, buffer=512)
    SOUND_ENABLED = True
except Exception:
    SOUND_ENABLED = False

# ==========================================
# RUTAS DE ASSETS Y GUARDADO
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else os.getcwd()
ASSETS_DIR = os.path.join(BASE_DIR, "assets")
SAVE_FILE = os.path.join(BASE_DIR, "ysimperial_save.json")
TEMP_SAVE_FILE = os.path.join(BASE_DIR, "ysimperial_save.tmp")


def get_asset_path(category, filename):
    return os.path.join(ASSETS_DIR, category, filename)


MAX_SPRITE_CACHE = 320
SPRITE_CACHE = {}
TEXT_CACHE = {}
MAX_UNITS_PER_SIDE = 28
MAX_PROJECTILES = 12


def _cache_sprite_put(key, surf):
    if key in SPRITE_CACHE:
        SPRITE_CACHE.pop(key)
    elif len(SPRITE_CACHE) >= MAX_SPRITE_CACHE:
        oldest_key = next(iter(SPRITE_CACHE))
        SPRITE_CACHE.pop(oldest_key, None)
    SPRITE_CACHE[key] = surf


def get_fixed_bridge_world_rect(river_x0, river_x1, by, shore_pad=18.0):
    x0 = float(river_x0) - shore_pad
    x1 = float(river_x1) + shore_pad
    y_top = float(by) + 10.0
    h = 90.0
    return pygame.Rect(int(x0), int(y_top), int(x1 - x0), int(h))


def draw_detailed_bridge(surf, world_rect, cam_x, cam_y, zoom=1.0, night_factor=0.0):
    x = int((world_rect.x - cam_x) * zoom)
    y = int((world_rect.y - cam_y) * zoom)
    w = max(12, int(world_rect.width * zoom))
    h = max(12, int(world_rect.height * zoom))

    if x + w < -20 or x > surf.get_width() + 20 or y + h < -20 or y > surf.get_height() + 20:
        return

    shadow_rect = pygame.Rect(x, y + max(2, int(6 * zoom)), w, h)
    pygame.draw.rect(surf, (14, 38, 68), shadow_rect, border_radius=max(3, int(6 * zoom)))

    deck_margin_y = max(3, int(h * 0.16))
    deck_rect = pygame.Rect(x, y + deck_margin_y, w, max(6, h - deck_margin_y * 2))
    pygame.draw.rect(surf, (126, 78, 38), deck_rect, border_radius=max(2, int(5 * zoom)))

    plank_step = max(8, int(12 * zoom))
    for px in range(deck_rect.x + max(2, int(4 * zoom)), deck_rect.right - max(2, int(4 * zoom)), plank_step):
        p_col = (138, 86, 44) if ((px // plank_step) % 2 == 0) else (118, 72, 36)
        pygame.draw.line(
            surf,
            p_col,
            (px, deck_rect.top + max(1, int(2 * zoom))),
            (px, deck_rect.bottom - max(1, int(2 * zoom))),
            max(1, int(2 * zoom)),
        )

    rail_h = max(3, int(5 * zoom))
    pygame.draw.rect(surf, (92, 54, 24), pygame.Rect(x, y, w, rail_h), border_radius=2)
    pygame.draw.rect(surf, (82, 48, 20), pygame.Rect(x, y + h - rail_h, w, rail_h), border_radius=2)
    pygame.draw.rect(surf, (58, 36, 18), deck_rect, max(1, int(2 * zoom)), border_radius=max(2, int(5 * zoom)))


def clear_sprite_cache():
    SPRITE_CACHE.clear()


def get_cached_text(font, text, color):
    key = (id(font), text, color)
    surf = TEXT_CACHE.get(key)
    if surf is None:
        if len(TEXT_CACHE) > 256:
            TEXT_CACHE.clear()
        surf = font.render(text, True, color)
        TEXT_CACHE[key] = surf
    return surf


def load_sprite(category, name, size, flip_x=False):
    w = max(4, int(size[0]))
    h = max(4, int(size[1]))
    key = (category, name, w, h, bool(flip_x))
    if key in SPRITE_CACHE:
        val = SPRITE_CACHE.pop(key)
        SPRITE_CACHE[key] = val
        return val

    base_key = (category, name, w, h, False)
    base_img = SPRITE_CACHE.get(base_key)
    if base_img is None:
        path = get_asset_path(category, f"{name}.png")
        if os.path.exists(path):
            try:
                img = pygame.image.load(path).convert_alpha()
                base_img = pygame.transform.scale(img, (w, h))
                _cache_sprite_put(base_key, base_img)
            except Exception:
                base_img = None

    if base_img is None:
        return None

    if flip_x:
        flipped = pygame.transform.flip(base_img, True, False)
        _cache_sprite_put(key, flipped)
        return flipped
    return base_img


def load_first_sprite(category, names, size, flip_x=False):
    for name in names:
        img = load_sprite(category, name, size, flip_x=flip_x)
        if img is not None:
            return img
    return None


def resolve_unit_sprite(nation_name, utype, age_idx, size, flip_x=False, work_candidates=None):
    civ_id = NATIONS.get(nation_name, NATIONS["Venezuela"])["id_unique"]
    if utype == "unica":
        return load_first_sprite("unique", [f"{civ_id}_e{age_idx + 1}", civ_id], size, flip_x=flip_x)
    if work_candidates:
        prefixed = [f"{civ_id}_{w}" for w in work_candidates]
        img = load_first_sprite("units", prefixed + work_candidates, size, flip_x=flip_x)
        if img is not None:
            return img
    candidates = [f"{civ_id}_{utype}_e{age_idx + 1}", f"{civ_id}_{utype}", f"{utype}_e{age_idx + 1}", utype]
    return load_first_sprite("units", candidates, size, flip_x=flip_x)


# ==========================================
# SONIDOS SINTETIZADOS
# ==========================================
def make_sound(freq, duration_ms, vol=0.2, wave="square"):
    if not SOUND_ENABLED:
        return None
    sample_rate = 22050
    n_samples = int(sample_rate * duration_ms / 1000.0)
    buf = array.array("h")
    amp = int(32767 * vol)
    for i in range(n_samples):
        t = i / sample_rate
        env = max(0.0, 1.0 - (i / n_samples))
        if wave == "square":
            val = amp if math.sin(2 * math.pi * freq * t) >= 0 else -amp
        elif wave == "noise":
            val = random.randint(-amp, amp)
        else:
            val = int(amp * math.sin(2 * math.pi * freq * t))
        buf.append(int(val * env))
    return pygame.mixer.Sound(buffer=buf)


SFX_CLICK = make_sound(620, 45, 0.12, "sine")
SFX_SHOT = make_sound(160, 90, 0.18, "noise")
SFX_CANNON = make_sound(105, 150, 0.24, "noise")
SFX_BUILD = make_sound(320, 120, 0.15, "square")
SFX_AGE = make_sound(520, 320, 0.22, "sine")
SFX_GATHER_VARIANTS = [
    make_sound(410, 42, 0.08, "sine"),
    make_sound(465, 42, 0.08, "sine"),
    make_sound(510, 42, 0.08, "sine"),
]


def play_sfx(snd):
    if snd:
        try:
            snd.play()
        except Exception:
            pass


def play_gather_tick():
    if SFX_GATHER_VARIANTS:
        play_sfx(random.choice(SFX_GATHER_VARIANTS))


# ==========================================
# PANTALLA ADAPTATIVA MÓVIL
# ==========================================
info = pygame.display.Info()
req_w = info.current_w if info.current_w > 0 else 800
req_h = info.current_h if info.current_h > 0 else 480
if req_w > 1280 and req_h > 800:
    req_w, req_h = 1080, 680

SCREEN = pygame.display.set_mode((req_w, req_h), pygame.RESIZABLE)
pygame.display.set_caption("YSIMPERIAL - GMi (Maikel Gil)")
CLOCK = pygame.time.Clock()

FOG_CELL = 160


def refresh_metrics():
    global SCREEN_W, SCREEN_H, IS_MOBILE, TOP_BAR_H, BOTTOM_BAR_H, SPR_SCALE
    global FONT_XS, FONT_SM, FONT_MD, FONT_LG
    SCREEN_W, SCREEN_H = SCREEN.get_size()
    IS_MOBILE = SCREEN_W < 920
    SPR_SCALE = 1.45 if IS_MOBILE else 1.20
    TOP_BAR_H = 56 if IS_MOBILE else 46
    BOTTOM_BAR_H = 224 if IS_MOBILE else 174
    FONT_XS = pygame.font.SysFont("sans", 12, bold=True)
    FONT_SM = pygame.font.SysFont("sans", 14, bold=True)
    FONT_MD = pygame.font.SysFont("sans", 17 if IS_MOBILE else 18, bold=True)
    FONT_LG = pygame.font.SysFont("sans", 22 if IS_MOBILE else 26, bold=True)
    TEXT_CACHE.clear()
    SPRITE_CACHE.clear()


refresh_metrics()

# Colores base
WHITE = (255, 255, 255)
BLACK = (15, 18, 22)
GRAY = (130, 138, 150)
DARK_UI = (24, 28, 36)
PANEL_BG = (32, 38, 48)
BORDER_UI = (75, 88, 110)
GOLD_COL = (245, 195, 65)
SILVER_COL = (195, 210, 225)
COAL_COL = (70, 75, 85)
WOOD_COL = (139, 90, 43)
STONE_COL = (155, 160, 165)
FOOD_COL = (225, 85, 75)
GREEN = (46, 204, 113)
RED = (231, 76, 60)
BLUE = (52, 152, 219)
CYAN = (26, 188, 156)
SAND_COL = (194, 178, 128)
COFFEE_COL = (111, 78, 55)

MAP_W, MAP_H = 4000, 2800

DAY_CYCLE_FRAMES = 3600
WEATHER_MODES = ["sol", "lluvia", "nieve"]
WEATHER_LABELS = {"sol": "Sol", "lluvia": "Lluvia", "nieve": "Nieve"}
WEATHER_CHANGE_INTERVAL = 1500

# ==========================================
# BIOMAS DE MAPA Y DIFICULTADES IA
# ==========================================
MAP_BIOMES = {
    "Continental": {
        "ground": (56, 118, 62),
        "ground_alt": (49, 106, 55),
        "water": (32, 88, 145),
        "shore": (62, 132, 185),
        "bridge": (194, 178, 128),
        "river_w": (300, 380),
        "trees": 24,
        "animals": 9,
        "minerals": 12,
        "desc": "Equilibrado: bosques, caza y minas repartidas.",
    },
    "Selva": {
        "ground": (34, 104, 48),
        "ground_alt": (26, 86, 39),
        "water": (24, 96, 118),
        "shore": (54, 126, 98),
        "bridge": (132, 88, 42),
        "river_w": (340, 420),
        "trees": 32,
        "animals": 10,
        "minerals": 10,
        "desc": "Bosques densos y abundante madera/alimento.",
    },
    "Desierto": {
        "ground": (204, 174, 106),
        "ground_alt": (188, 156, 88),
        "water": (44, 126, 156),
        "shore": (222, 196, 132),
        "bridge": (168, 126, 72),
        "river_w": (240, 310),
        "trees": 11,
        "animals": 7,
        "minerals": 16,
        "desc": "Poca madera y terreno abierto; abundan minas.",
    },
    "Nieve": {
        "ground": (208, 222, 232),
        "ground_alt": (186, 204, 218),
        "water": (42, 82, 126),
        "shore": (138, 166, 192),
        "bridge": (122, 92, 66),
        "river_w": (280, 360),
        "trees": 20,
        "animals": 12,
        "minerals": 13,
        "desc": "Tundra fría con abundante caza mayor y combates claros.",
    },
}
MAP_BIOME_NAMES = list(MAP_BIOMES.keys())

DIFFICULTIES = {
    "Principiante": {
        "label": "Principiante",
        "ai_tick": 130,
        "ai_start_mult": 0.75,
        "ai_atk_size": 7,
        "ai_def_size": 2,
        "ai_aggro": 0.48,
        "desc": "IA calmada y económica; ideal para aprender.",
    },
    "Normal": {
        "label": "Normal",
        "ai_tick": 90,
        "ai_start_mult": 1.00,
        "ai_atk_size": 4,
        "ai_def_size": 3,
        "ai_aggro": 0.78,
        "desc": "IA equilibrada con guardia defensiva, cruce de puentes y ataques.",
    },
    "Difícil": {
        "label": "Difícil",
        "ai_tick": 64,
        "ai_start_mult": 1.25,
        "ai_atk_size": 3,
        "ai_def_size": 4,
        "ai_aggro": 0.92,
        "desc": "IA rápida con mejor economía, defensa activa y flanqueo.",
    },
    "Experto": {
        "label": "Experto",
        "ai_tick": 48,
        "ai_start_mult": 1.50,
        "ai_atk_size": 3,
        "ai_def_size": 5,
        "ai_aggro": 1.00,
        "desc": "IA estratégica y agresiva: defiende, cruza puentes y presiona.",
    },
}
DIFFICULTY_NAMES = list(DIFFICULTIES.keys())

MAP_LAYOUTS = [
    ("con_rio", "Con Río"),
    ("sin_rio", "Sin Río"),
]

# ==========================================
# 19 CIVILIZACIONES POR REGIÓN
# ==========================================
NATIONS = {
    "España": {
        "id_unique": "espana", "region": "Europa", "color": (192, 57, 43), "secondary": (241, 196, 15),
        "bonus_desc": "+20% ataque Infantería y resistencia edificios",
        "cav_mult": 1.05, "inf_mult": 1.20, "art_mult": 1.15, "nav_mult": 1.15, "gold_mult": 1.0,
        "unique_unit": {"name": "Tercio Español", "building": "castillo", "cat": "inf", "hp": 180, "atk": 30, "speed": 1.95, "range": 100, "train_ticks": 170, "cost": {"alimentos": 75, "oro": 45}},
        "hero": "Gonzalo de Córdoba",
    },
    "Francia": {
        "id_unique": "francia", "region": "Europa", "color": (41, 128, 185), "secondary": (236, 240, 241),
        "bonus_desc": "+25% poder de Artillería y velocidad de recarga",
        "cav_mult": 1.15, "inf_mult": 1.05, "art_mult": 1.25, "nav_mult": 1.05, "gold_mult": 1.0,
        "unique_unit": {"name": "Coracero Imperial", "building": "castillo", "cat": "cav", "hp": 225, "atk": 34, "speed": 2.95, "range": 35, "train_ticks": 185, "cost": {"alimentos": 95, "oro": 60}},
        "hero": "Napoleón Bonaparte",
    },
    "Gran Bretaña": {
        "id_unique": "gran_bretana", "region": "Europa", "color": (214, 48, 49), "secondary": (9, 132, 227),
        "bonus_desc": "+25% poder Naval y alcance de Infantería",
        "cav_mult": 1.05, "inf_mult": 1.15, "art_mult": 1.10, "nav_mult": 1.25, "gold_mult": 1.10,
        "unique_unit": {"name": "Casaca Roja", "building": "castillo", "cat": "inf", "hp": 165, "atk": 32, "speed": 1.95, "range": 140, "train_ticks": 165, "cost": {"alimentos": 70, "oro": 45}},
        "hero": "Duque de Wellington",
    },
    "Portugal": {
        "id_unique": "portugal", "region": "Europa", "color": (39, 174, 96), "secondary": (231, 76, 60),
        "bonus_desc": "+25% extracción de Oro y alcance de barcos",
        "cav_mult": 1.05, "inf_mult": 1.10, "art_mult": 1.10, "nav_mult": 1.20, "gold_mult": 1.25,
        "unique_unit": {"name": "Cazador Lusitano", "building": "castillo", "cat": "inf", "hp": 155, "atk": 33, "speed": 2.25, "range": 145, "train_ticks": 165, "cost": {"alimentos": 65, "oro": 50}},
        "hero": "Vasco da Gama",
    },
    "Prusia": {
        "id_unique": "prusia", "region": "Europa", "color": (44, 62, 80), "secondary": (236, 240, 241),
        "bonus_desc": "+25% ataque y disciplina en toda la Infantería",
        "cav_mult": 1.10, "inf_mult": 1.25, "art_mult": 1.15, "nav_mult": 1.0, "gold_mult": 1.0,
        "unique_unit": {"name": "Granadero Prusiano", "building": "castillo", "cat": "inf", "hp": 190, "atk": 36, "speed": 2.05, "range": 120, "train_ticks": 175, "cost": {"alimentos": 80, "oro": 55}},
        "hero": "Federico el Grande",
    },
    "Rusia": {
        "id_unique": "rusia", "region": "Europa", "color": (22, 160, 133), "secondary": (241, 196, 15),
        "bonus_desc": "+25% velocidad de Caballería y resistencia al frío",
        "cav_mult": 1.25, "inf_mult": 1.10, "art_mult": 1.15, "nav_mult": 1.0, "gold_mult": 1.0,
        "unique_unit": {"name": "Cosaco del Don", "building": "castillo", "cat": "cav", "hp": 195, "atk": 32, "speed": 3.55, "range": 40, "train_ticks": 175, "cost": {"alimentos": 85, "oro": 45}},
        "hero": "Mijaíl Kutúzov",
    },
    "Imperio Otomano": {
        "id_unique": "imperio_otomano", "region": "Europa", "color": (192, 57, 43), "secondary": (46, 204, 113),
        "bonus_desc": "+30% daño de Artillería pesada y asedio",
        "cav_mult": 1.15, "inf_mult": 1.10, "art_mult": 1.30, "nav_mult": 1.10, "gold_mult": 1.0,
        "unique_unit": {"name": "Jenízaro", "building": "castillo", "cat": "inf", "hp": 175, "atk": 35, "speed": 2.05, "range": 125, "train_ticks": 170, "cost": {"alimentos": 80, "oro": 50}},
        "hero": "Solimán el Magnífico",
    },
    "Suecia": {
        "id_unique": "suecia", "region": "Europa", "color": (52, 152, 219), "secondary": (241, 196, 15),
        "bonus_desc": "+20% ataque de Caballería y Artillería móvil",
        "cav_mult": 1.20, "inf_mult": 1.15, "art_mult": 1.20, "nav_mult": 1.05, "gold_mult": 1.0,
        "unique_unit": {"name": "Caroleano", "building": "castillo", "cat": "inf", "hp": 185, "atk": 33, "speed": 2.25, "range": 105, "train_ticks": 170, "cost": {"alimentos": 75, "oro": 50}},
        "hero": "Gustavo Adolfo",
    },
    "Venezuela": {
        "id_unique": "venezuela", "region": "América", "color": (241, 196, 15), "secondary": (41, 128, 185),
        "bonus_desc": "+30% velocidad y ataque de Caballería llanera",
        "cav_mult": 1.30, "inf_mult": 1.10, "art_mult": 1.05, "nav_mult": 1.05, "gold_mult": 1.05,
        "unique_unit": {"name": "Llanero de Páez", "building": "castillo", "cat": "cav", "hp": 210, "atk": 37, "speed": 3.75, "range": 38, "train_ticks": 170, "cost": {"alimentos": 85, "oro": 45}},
        "hero": "Simón Bolívar",
    },
    "Gran Colombia": {
        "id_unique": "gran_colombia", "region": "América", "color": (230, 126, 34), "secondary": (52, 73, 94),
        "bonus_desc": "+20% ataque combinado Infantería y Caballería",
        "cav_mult": 1.20, "inf_mult": 1.20, "art_mult": 1.05, "nav_mult": 1.05, "gold_mult": 1.0,
        "unique_unit": {"name": "Legión Británica", "building": "castillo", "cat": "inf", "hp": 180, "atk": 33, "speed": 2.15, "range": 130, "train_ticks": 170, "cost": {"alimentos": 75, "oro": 50}},
        "hero": "Francisco de Santander",
    },
    "Argentina": {
        "id_unique": "argentina", "region": "América", "color": (116, 185, 255), "secondary": (255, 255, 255),
        "bonus_desc": "+25% ataque de Caballería y cruce rápido",
        "cav_mult": 1.25, "inf_mult": 1.15, "art_mult": 1.05, "nav_mult": 1.05, "gold_mult": 1.0,
        "unique_unit": {"name": "Granadero a Caballo", "building": "castillo", "cat": "cav", "hp": 220, "atk": 35, "speed": 3.45, "range": 38, "train_ticks": 180, "cost": {"alimentos": 90, "oro": 55}},
        "hero": "José de San Martín",
    },
    "México": {
        "id_unique": "mexico", "region": "América", "color": (39, 174, 96), "secondary": (192, 57, 43),
        "bonus_desc": "+30% extracción de Plata y Oro en minas",
        "cav_mult": 1.15, "inf_mult": 1.10, "art_mult": 1.10, "nav_mult": 1.0, "gold_mult": 1.30,
        "unique_unit": {"name": "Chinaco", "building": "castillo", "cat": "cav", "hp": 195, "atk": 33, "speed": 3.55, "range": 90, "train_ticks": 170, "cost": {"alimentos": 80, "oro": 45}},
        "hero": "Miguel Hidalgo",
    },
    "Estados Unidos": {
        "id_unique": "estados_unidos", "region": "América", "color": (41, 128, 185), "secondary": (192, 57, 43),
        "bonus_desc": "+20% recolección general y alcance de fusileros",
        "cav_mult": 1.10, "inf_mult": 1.20, "art_mult": 1.15, "nav_mult": 1.15, "gold_mult": 1.10,
        "unique_unit": {"name": "Tirador de Kentucky", "building": "castillo", "cat": "inf", "hp": 150, "atk": 37, "speed": 2.15, "range": 160, "train_ticks": 165, "cost": {"alimentos": 70, "oro": 50}},
        "hero": "George Washington",
    },
    "Japón": {
        "id_unique": "japon", "region": "Asia", "color": (231, 76, 60), "secondary": (255, 255, 255),
        "bonus_desc": "+25% daño cuerpo a cuerpo y disciplina Samurái",
        "cav_mult": 1.20, "inf_mult": 1.25, "art_mult": 1.0, "nav_mult": 1.15, "gold_mult": 1.0,
        "unique_unit": {"name": "Samurái Hatamoto", "building": "castillo", "cat": "inf", "hp": 220, "atk": 40, "speed": 2.55, "range": 35, "train_ticks": 185, "cost": {"alimentos": 85, "oro": 55}},
        "hero": "Tokugawa Ieyasu",
    },
    "China Qing": {
        "id_unique": "china_qing", "region": "Asia", "color": (243, 156, 18), "secondary": (41, 128, 185),
        "bonus_desc": "+25% ataque de Artillería y pólvora imperial",
        "cav_mult": 1.10, "inf_mult": 1.15, "art_mult": 1.25, "nav_mult": 1.05, "gold_mult": 1.10,
        "unique_unit": {"name": "Cañón Dragón", "building": "castillo", "cat": "art", "hp": 175, "atk": 60, "speed": 1.45, "range": 215, "train_ticks": 215, "cost": {"madera": 110, "oro": 90, "carbon": 50}},
        "hero": "Emperador Kangxi",
    },
    "Imperio Maratha": {
        "id_unique": "imperio_maratha", "region": "Asia", "color": (211, 84, 0), "secondary": (241, 196, 15),
        "bonus_desc": "+25% velocidad de Caballería ligera y saqueo",
        "cav_mult": 1.25, "inf_mult": 1.15, "art_mult": 1.05, "nav_mult": 1.10, "gold_mult": 1.10,
        "unique_unit": {"name": "Jinete Sowar", "building": "castillo", "cat": "cav", "hp": 205, "atk": 35, "speed": 3.65, "range": 40, "train_ticks": 175, "cost": {"alimentos": 85, "oro": 45}},
        "hero": "Shivaji Maharaj",
    },
    "Etiopía": {
        "id_unique": "etiopia", "region": "África", "color": (39, 174, 96), "secondary": (241, 196, 15),
        "bonus_desc": "+25% ataque de Infantería y resistencia en terreno",
        "cav_mult": 1.10, "inf_mult": 1.25, "art_mult": 1.15, "nav_mult": 1.0, "gold_mult": 1.10,
        "unique_unit": {"name": "Guerrero Shotel", "building": "castillo", "cat": "inf", "hp": 190, "atk": 38, "speed": 2.65, "range": 35, "train_ticks": 170, "cost": {"alimentos": 75, "oro": 45}},
        "hero": "Menelik II",
    },
    "Imperio Zulú": {
        "id_unique": "imperio_zulu", "region": "África", "color": (142, 68, 173), "secondary": (241, 196, 15),
        "bonus_desc": "+35% velocidad y carga cuerpo a cuerpo Impi",
        "cav_mult": 1.15, "inf_mult": 1.30, "art_mult": 1.0, "nav_mult": 1.0, "gold_mult": 1.0,
        "unique_unit": {"name": "Guerrero Impi", "building": "castillo", "cat": "inf", "hp": 185, "atk": 39, "speed": 3.15, "range": 35, "train_ticks": 165, "cost": {"alimentos": 75, "oro": 35}},
        "hero": "Shaka Zulú",
    },
    "Marruecos": {
        "id_unique": "marruecos", "region": "África", "color": (192, 57, 43), "secondary": (39, 174, 96),
        "bonus_desc": "+25% ataque de Caballería del desierto y comercio",
        "cav_mult": 1.25, "inf_mult": 1.10, "art_mult": 1.10, "nav_mult": 1.15, "gold_mult": 1.15,
        "unique_unit": {"name": "Guardia Negra", "building": "castillo", "cat": "cav", "hp": 215, "atk": 34, "speed": 3.35, "range": 95, "train_ticks": 175, "cost": {"alimentos": 90, "oro": 55}},
        "hero": "Ismaíl de Marruecos",
    },
}

NATION_NAMES = list(NATIONS.keys())

REGION_TECHS = {
    "Europa": [
        {"tier": 1, "code": "eu_t1", "name": "Doctrina de Línea", "desc": "+15% ATK Infantería y Artillería", "xp_cost": 90, "atk_bonus": 0.15},
        {"tier": 2, "code": "eu_t2", "name": "Bastiones de Pólvora", "desc": "+18% HP Edificios y +10% ATK total", "xp_cost": 150, "hp_bonus": 0.12, "atk_bonus": 0.10},
        {"tier": 3, "code": "eu_t3", "name": "Hegemonía Imperial", "desc": "+20% ATK y +15% HP a todas las tropas", "xp_cost": 220, "atk_bonus": 0.20, "hp_bonus": 0.15},
    ],
    "América": [
        {"tier": 1, "code": "am_t1", "name": "Carga en Sabana", "desc": "+15% Velocidad y +12% ATK Caballería", "xp_cost": 90, "speed_bonus": 0.15, "atk_bonus": 0.12},
        {"tier": 2, "code": "am_t2", "name": "Rutas de Frontera", "desc": "+18% recolección y +10% ATK tropas", "xp_cost": 150, "gather_bonus": 0.18, "atk_bonus": 0.10},
        {"tier": 3, "code": "am_t3", "name": "Soberanía Continental", "desc": "+20% ATK y +15% HP a todas las tropas", "xp_cost": 220, "atk_bonus": 0.20, "hp_bonus": 0.15},
    ],
    "Asia": [
        {"tier": 1, "code": "as_t1", "name": "Código y Pólvora", "desc": "+15% ATK Infantería y Artillería", "xp_cost": 90, "atk_bonus": 0.15},
        {"tier": 2, "code": "as_t2", "name": "Ingeniería de Asedio", "desc": "+18% ATK y +12% HP tropas", "xp_cost": 150, "atk_bonus": 0.18, "hp_bonus": 0.12},
        {"tier": 3, "code": "as_t3", "name": "Mandato Celestial", "desc": "+20% ATK, +15% HP y +10% Velocidad", "xp_cost": 220, "atk_bonus": 0.20, "hp_bonus": 0.15, "speed_bonus": 0.10},
    ],
    "África": [
        {"tier": 1, "code": "af_t1", "name": "Asalto de Vanguardia", "desc": "+18% Velocidad y +12% ATK Infantería", "xp_cost": 90, "speed_bonus": 0.18, "atk_bonus": 0.12},
        {"tier": 2, "code": "af_t2", "name": "Resistencia de Tierras", "desc": "+18% HP tropas y +15% recolección", "xp_cost": 150, "hp_bonus": 0.18, "gather_bonus": 0.15},
        {"tier": 3, "code": "af_t3", "name": "Imperio Invicto", "desc": "+20% ATK y +18% HP a todas las tropas", "xp_cost": 220, "atk_bonus": 0.20, "hp_bonus": 0.18},
    ],
}


def get_nation_tech_tree(nation_name):
    ndata = NATIONS.get(nation_name, NATIONS["Venezuela"])
    region = ndata.get("region", "América")
    u_name = ndata["unique_unit"]["name"]
    hero_name = ndata["hero"]
    base_region_techs = REGION_TECHS.get(region, REGION_TECHS["América"])
    return [
        {
            "id": f"{ndata['id_unique']}_t1",
            "name": f"{base_region_techs[0]['name']} ({nation_name})",
            "desc": f"{base_region_techs[0]['desc']} — {hero_name}",
            "xp_cost": base_region_techs[0]["xp_cost"],
            "req_age": 1,
            "atk_bonus": base_region_techs[0].get("atk_bonus", 0.12),
            "speed_bonus": base_region_techs[0].get("speed_bonus", 0.0),
        },
        {
            "id": f"{ndata['id_unique']}_t2",
            "name": f"Legado de {u_name}",
            "desc": "+18% ATK y +15% HP a tu Unidad Única y tropas",
            "xp_cost": base_region_techs[1]["xp_cost"],
            "req_age": 2,
            "atk_bonus": base_region_techs[1].get("atk_bonus", 0.15),
            "hp_bonus": base_region_techs[1].get("hp_bonus", 0.15),
        },
        {
            "id": f"{ndata['id_unique']}_t3",
            "name": f"{base_region_techs[2]['name']}",
            "desc": "+22% ATK, +18% HP y +10% Velocidad global",
            "xp_cost": base_region_techs[2]["xp_cost"],
            "req_age": 3,
            "atk_bonus": 0.22,
            "hp_bonus": 0.18,
            "speed_bonus": 0.10,
        },
    ]


AGES = [
    "I. Alta Edad Media / Desc.",
    "II. Edad Feudal / Colonización",
    "III. Edad de los Castillos / Ind.",
    "IV. Edad Imperial",
]

AGE_COSTS = [
    None,
    {"alimentos": 200, "madera": 150, "piedra": 100, "oro": 100, "plata": 50, "carbon": 0},
    {"alimentos": 350, "madera": 250, "piedra": 200, "oro": 200, "plata": 150, "carbon": 100},
    {"alimentos": 500, "madera": 400, "piedra": 350, "oro": 350, "plata": 250, "carbon": 250},
]

METROPOLIS_CARDS = [
    {"id": "supply_basic", "name": "Caravana de Suministros", "desc": "+250 Alim, +200 Mad, +150 Pie", "xp_cost": 100, "grant": {"alimentos": 250, "madera": 200, "piedra": 150}},
    {"id": "supply_metals", "name": "Flota de Metales y Carbón", "desc": "+200 Oro, +200 Plata, +150 Carbón", "xp_cost": 140, "grant": {"oro": 200, "plata": 200, "carbon": 150}},
    {"id": "reinforce_militia", "name": "Regimiento de Milicia", "desc": "Despliega 3 Milicianos en tu Metrópoli", "xp_cost": 120, "units": ["milicia", "milicia", "milicia"]},
    {"id": "reinforce_unique", "name": "Guardia Nacional Única", "desc": "Despliega 2 Unidades Únicas de tu nación", "xp_cost": 175, "units": ["unica", "unica"]},
    {"id": "reinforce_art", "name": "Batería de Artillería", "desc": "Despliega 2 Cañones de Asedio", "xp_cost": 220, "units": ["artilleria", "artilleria"]},
    {"id": "summon_hero", "name": "Llegada del Líder Supremo", "desc": "Despliega tu Héroe Nacional (+35% Aura)", "xp_cost": 240, "units": ["heroe"]},
]


# ==========================================
# ENTIDADES DEL JUEGO
# ==========================================
class ResourceNode:
    def __init__(self, rtype, x, y, amount=1200, variant=None, is_animal=False, rng=None, livestock_kind=None, home_building=None):
        self.rtype = rtype
        self.x = float(x)
        self.y = float(y)
        self.max_amount = amount
        self.amount = amount
        self.radius = 22 if is_animal else 25
        self.variant = variant
        self.is_animal = is_animal
        self.livestock_kind = livestock_kind
        self.home_building = home_building
        self.max_hp = 70 if is_animal else 1
        self.hp = self.max_hp
        self.dead = False
        self.rng = rng or random
        self.move_timer = self.rng.randint(0, 60)
        self.wander_ang = self.rng.uniform(0, 6.28)
        self.facing_left = False

    def get_draw_radius(self, zoom=1.0):
        return max(4, int(self.radius * SPR_SCALE * zoom))

    def get_color(self):
        return {
            "alimentos": FOOD_COL, "madera": WOOD_COL, "piedra": STONE_COL,
            "oro": GOLD_COL, "plata": SILVER_COL, "carbon": COAL_COL,
        }[self.rtype]

    def _dist2_to_building_edge(self, px, py, b):
        half = b.get_draw_size(1.0) * 0.5
        cx = max(b.x - half, min(px, b.x + half))
        cy = max(b.y - half, min(py, b.y + half))
        dx = px - cx
        dy = py - cy
        return dx * dx + dy * dy

    def _can_animal_step(self, nx, ny, game):
        if nx < 60 or nx > MAP_W - 60 or ny < 60 or ny > MAP_H - 60:
            return False
        if game.is_water_x(nx):
            return False
        if self.home_building and self.home_building.hp > 0:
            if math.hypot(nx - self.home_building.x, ny - self.home_building.y) > 155.0:
                return False
        min_clear = max(6.0, self.radius * 0.72)
        min_clear2 = min_clear * min_clear
        for b in game.buildings:
            if b.hp <= 0 or b.btype == "puente":
                continue
            half = b.get_draw_size(1.0) * 0.5 + min_clear + 4
            if abs(nx - b.x) > half or abs(ny - b.y) > half:
                continue
            cur_d2 = self._dist2_to_building_edge(self.x, self.y, b)
            new_d2 = self._dist2_to_building_edge(nx, ny, b)
            if new_d2 < min_clear2 and new_d2 <= cur_d2 + 0.25:
                return False
        return True

    def update(self, game):
        if not self.is_animal or self.amount <= 0 or self.dead:
            return
        self.move_timer += 1
        if self.move_timer % 8 != 0:
            return
        if self.home_building and self.home_building.hp > 0:
            if math.hypot(self.x - self.home_building.x, self.y - self.home_building.y) > 135.0:
                self.wander_ang = math.atan2(self.home_building.y - self.y, self.home_building.x - self.x)
        if self.move_timer % 56 == 0:
            self.wander_ang += self.rng.uniform(-1.1, 1.1)
        speed = 2.1
        for offset in (0.0, 0.65, -0.65, math.pi):
            ang = self.wander_ang + offset
            nx = self.x + math.cos(ang) * speed
            ny = self.y + math.sin(ang) * speed
            if self._can_animal_step(nx, ny, game):
                if abs(nx - self.x) > 0.05:
                    self.facing_left = nx < self.x
                self.x, self.y = nx, ny
                self.wander_ang = ang
                return
        self.wander_ang += self.rng.uniform(0.8, 2.2)

    def draw(self, surf, cam_x, cam_y, zoom=1.0):
        if self.amount <= 0:
            return
        sx, sy = int((self.x - cam_x) * zoom), int((self.y - cam_y) * zoom)
        r_vis = self.get_draw_radius(zoom)
        if not (-r_vis - 24 <= sx <= surf.get_width() + r_vis + 24 and -r_vis - 24 <= sy <= surf.get_height() + r_vis + 24):
            return

        spr_size = (r_vis * 2 + max(4, int(10 * zoom)), r_vis * 2 + max(4, int(10 * zoom)))
        flip_flag = bool(self.is_animal and self.facing_left)

        if self.is_animal and self.dead:
            dead_h = max(4, int(spr_size[1] * 0.65))
            dead_size = (spr_size[0], dead_h)
            img = load_first_sprite("resources", ["animal_muerto", "animal_dead", "venado_muerto"], dead_size, flip_x=flip_flag)
            if img:
                surf.blit(img, (sx - dead_size[0] // 2, sy - dead_size[1] // 2 + max(2, int(4 * zoom))))
            else:
                pygame.draw.ellipse(surf, (105, 65, 45), (sx - r_vis, sy - int(r_vis * 0.45), r_vis * 2, int(r_vis * 0.9)))
        else:
            variants_try = []
            if self.variant:
                variants_try.append(self.variant)
            if self.livestock_kind == "vaca":
                variants_try.extend(["vaca", "cow", "animal"])
            elif self.livestock_kind == "cochino":
                variants_try.extend(["cochino", "cerdo", "pig", "animal"])
            elif self.is_animal:
                variants_try.append("animal")
            img = load_first_sprite("resources", variants_try, spr_size, flip_x=flip_flag) if variants_try else None
            if not img:
                img = load_sprite("resources", self.rtype, spr_size, flip_x=False)

            if img:
                surf.blit(img, (sx - spr_size[0] // 2, sy - spr_size[1] // 2))
            else:
                if self.is_animal:
                    col_a = (225, 220, 210) if self.livestock_kind == "vaca" else ((235, 155, 165) if self.livestock_kind == "cochino" else (165, 105, 60))
                    pygame.draw.ellipse(surf, col_a, (sx - r_vis, sy - int(r_vis * 0.65), r_vis * 2, int(r_vis * 1.3)))
                else:
                    pygame.draw.circle(surf, self.get_color(), (sx, sy), r_vis)

        if self.is_animal and not self.dead and self.hp < self.max_hp:
            hp_w = max(14, r_vis + 6)
            hp_ratio = max(0.0, self.hp / self.max_hp)
            pygame.draw.rect(surf, RED, (sx - hp_w // 2, sy - r_vis - 8, hp_w, 4))
            pygame.draw.rect(surf, GREEN, (sx - hp_w // 2, sy - r_vis - 8, int(hp_w * hp_ratio), 4))


class Building:
    STATS = {
        "metropoli": {"name": "Centro Urbano / Metrópoli", "hp": 2200, "size": 84, "cost": {}, "build_ticks": 180, "min_age": 0},
        "almacen": {"name": "Almacén de Recursos", "hp": 520, "size": 52, "cost": {"madera": 75}, "build_ticks": 130, "min_age": 0},
        "molino": {"name": "Molino (+Alimento)", "hp": 480, "size": 54, "cost": {"madera": 80, "piedra": 30}, "build_ticks": 150, "min_age": 0},
        "casa": {"name": "Casa (+8 Población)", "hp": 350, "size": 46, "cost": {"madera": 50}, "build_ticks": 120, "min_age": 0},
        "puente": {"name": "Puente de Madera", "hp": 800, "size": 84, "cost": {"madera": 90}, "build_ticks": 140, "min_age": 0},
        "ganaderia": {"name": "Ganadería (Vacas / Cochinos)", "hp": 560, "size": 66, "cost": {"madera": 100, "alimentos": 50}, "build_ticks": 175, "min_age": 1},
        "mercado": {"name": "Mercado (Intercambio)", "hp": 620, "size": 64, "cost": {"madera": 110, "oro": 40}, "build_ticks": 185, "min_age": 1},
        "herreria": {"name": "Herrería (+ATK / +HP)", "hp": 680, "size": 60, "cost": {"madera": 100, "piedra": 70}, "build_ticks": 200, "min_age": 1},
        "hospital": {"name": "Hospital (Cura Aliados)", "hp": 650, "size": 60, "cost": {"madera": 110, "alimentos": 80}, "build_ticks": 195, "min_age": 1},
        "cuartel": {"name": "Cuartel Infantería", "hp": 750, "size": 64, "cost": {"madera": 120, "piedra": 60}, "build_ticks": 240, "min_age": 1},
        "castillo": {"name": "Castillo (Unidad Única)", "hp": 1450, "size": 82, "cost": {"piedra": 180, "madera": 140, "oro": 70}, "build_ticks": 270, "min_age": 1},
        "plantacion_cafe": {"name": "Plantación de Café (+Plata)", "hp": 450, "size": 58, "cost": {"madera": 90, "alimentos": 50}, "build_ticks": 165, "min_age": 1},
        "mina_excavacion": {"name": "Mina de Excavación (Oro/Carb/Pie)", "hp": 650, "size": 60, "cost": {"madera": 110, "piedra": 70}, "build_ticks": 190, "min_age": 1},
        "torre": {"name": "Torre de Vigilancia", "hp": 900, "size": 50, "cost": {"piedra": 110, "madera": 50}, "build_ticks": 220, "min_age": 1},
        "establo": {"name": "Establo Caballería", "hp": 700, "size": 64, "cost": {"madera": 140, "alimentos": 80}, "build_ticks": 260, "min_age": 2},
        "astillero": {"name": "Astillero Naval", "hp": 750, "size": 66, "cost": {"madera": 200, "oro": 80}, "build_ticks": 280, "min_age": 2},
        "fundicion": {"name": "Fundición Artillería", "hp": 800, "size": 66, "cost": {"piedra": 150, "oro": 100, "carbon": 80}, "build_ticks": 300, "min_age": 3},
    }

    LABELS = {
        "metropoli": "METROP", "almacen": "ALMAC", "molino": "MOLINO",
        "ganaderia": "GANAD", "mercado": "MERCA", "herreria": "HERRE", "hospital": "HOSPI",
        "castillo": "CASTI",
        "plantacion_cafe": "CAFÉ", "mina_excavacion": "MINA", "casa": "CASA",
        "torre": "TORRE", "puente": "PUENTE",
        "cuartel": "CUART", "establo": "ESTAB", "fundicion": "FUNDI", "astillero": "ASTIL",
    }

    WORK_OUTPUTS = {
        "molino": ["alimentos"],
        "ganaderia": ["alimentos"],
        "plantacion_cafe": ["plata"],
        "mina_excavacion": ["oro", "carbon", "piedra"],
    }

    def __init__(self, btype, x, y, owner, nation_name, constructed=True):
        self.btype = btype
        self.x = float(x)
        self.y = float(y)
        self.owner = owner
        self.nation_name = nation_name
        data = self.STATS[btype]
        self.name = data["name"]
        self.max_hp = data["hp"]
        self.hp = self.max_hp if constructed else max(40, int(self.max_hp * 0.2))
        self.size = data["size"]
        self.selected = False
        self.cooldown = 0
        self.heal_cooldown = 0
        self.breed_timer = 0
        self.constructed = constructed
        self.build_ticks_total = data.get("build_ticks", 150)
        self.build_progress = self.build_ticks_total if constructed else 0
        self.training_queue = []
        self.rally_pos = None
        self.hit_flash = 0
        self._last_alert_hp = self.hp

    def queue_unit(self, utype, total_ticks, label, cost=None):
        self.training_queue.append({
            "utype": utype,
            "total": max(20, int(total_ticks)),
            "progress": 0,
            "label": label,
            "cost": dict(cost) if cost else {},
        })

    def advance_construction(self, game, steps=1):
        if self.constructed:
            return
        self.build_progress = min(self.build_ticks_total, self.build_progress + steps)
        ratio = self.build_progress / max(1, self.build_ticks_total)
        self.hp = max(40, int(self.max_hp * (0.2 + 0.8 * ratio)))
        if self.build_progress >= self.build_ticks_total:
            self.constructed = True
            self.hp = self.max_hp
            self._last_alert_hp = self.hp
            game.on_building_completed(self)
            game.mark_fog_dirty()
            if self.owner == "player":
                game.xp += 18
                game.stats["buildings_built"] += 1
                play_sfx(SFX_BUILD)
                game.notify(f"¡{self.name} terminada!")

    def get_draw_size(self, zoom=1.0):
        return max(10, int(self.size * (1.25 if IS_MOBILE else 1.05) * zoom))

    def get_rect(self):
        sz = self.get_draw_size(1.0)
        return pygame.Rect(self.x - sz // 2, self.y - sz // 2, sz, sz)

    def get_render_rect_and_sprite(self, sx, sy, sz, zoom, game):
        if self.btype == "puente" and game and game.has_river():
            bridge_w = max(sz, int((game.river_x1 - game.river_x0 + 36) * zoom))
            bridge_h = max(int(24 * zoom), int(90 * zoom))
            rect = pygame.Rect(sx - bridge_w // 2, sy - bridge_h // 2, bridge_w, bridge_h)
            return rect, None, False

        rect = pygame.Rect(sx - sz // 2, sy - sz // 2, sz, sz)
        img = load_sprite("buildings", self.btype, (sz, sz))
        if not img and self.btype == "astillero":
            img = load_sprite("buildings", "muelle", (sz, sz))
        return rect, img, False

    def update(self, game):
        if self.hit_flash > 0:
            self.hit_flash -= 1
        if self.hp < self._last_alert_hp:
            if self.owner == "player" or game.are_allies("player", self.owner):
                game.add_minimap_alert(self.x, self.y, "Ataque a edificio")
            self._last_alert_hp = self.hp

        if not self.constructed:
            return
        if self.training_queue:
            job = self.training_queue[0]
            job["progress"] += 1
            if job["progress"] >= job["total"]:
                self.training_queue.pop(0)
                game.finish_trained_unit(self, job["utype"])

        if self.btype == "ganaderia":
            self.breed_timer += 1
            if self.breed_timer >= 540:
                self.breed_timer = 0
                game.spawn_livestock_for_ranch(self)

        if self.btype == "hospital":
            if self.heal_cooldown > 0:
                self.heal_cooldown -= 1
            else:
                self.heal_cooldown = 75
                rad2 = 220 * 220
                for u in game.units:
                    if u.hp > 0 and u.hp < u.max_hp and game.are_allies(self.owner, u.owner):
                        dx = u.x - self.x
                        dy = u.y - self.y
                        if dx * dx + dy * dy <= rad2:
                            u.hp = min(u.max_hp, u.hp + 12)

        if self.btype in ("torre", "metropoli", "castillo"):
            if self.cooldown > 0:
                self.cooldown -= 1
                return
            rng = 265 if self.btype == "castillo" else (245 if self.btype == "torre" else 205)
            rng2 = rng * rng
            dmg = 44 if self.btype == "castillo" else (36 if self.btype == "torre" else 24)
            for e in game.units:
                if game.are_enemies(self.owner, e.owner) and e.hp > 0:
                    dx = e.x - self.x
                    dy = e.y - self.y
                    if abs(dx) <= rng and abs(dy) <= rng and (dx * dx + dy * dy) <= rng2:
                        e.hp -= dmg
                        e.hit_flash = 4
                        self.cooldown = 60
                        game.add_projectile(self.x, self.y, e.x, e.y, 10, kind="arrow")
                        if game.are_allies("player", self.owner):
                            play_sfx(SFX_SHOT)
                        break

    def draw(self, surf, cam_x, cam_y, zoom=1.0, night_factor=0.0, game=None):
        sx, sy = int((self.x - cam_x) * zoom), int((self.y - cam_y) * zoom)
        sz = self.get_draw_size(zoom)
        if not (-sz * 2 - 32 <= sx <= surf.get_width() + sz * 2 + 32 and -sz * 2 - 32 <= sy <= surf.get_height() + sz * 2 + 32):
            return

        rect, img, _ = self.get_render_rect_and_sprite(sx, sy, sz, zoom, game)

        if self.btype == "puente" and game and game.has_river():
            w_rect = pygame.Rect(
                int(game.river_x0 - 18.0),
                int(self.y - 45.0),
                int((game.river_x1 - game.river_x0) + 36.0),
                90,
            )
            draw_detailed_bridge(surf, w_rect, cam_x, cam_y, zoom=zoom, night_factor=night_factor)
            if not self.constructed:
                pygame.draw.rect(surf, GOLD_COL, rect, 2, border_radius=4)
        elif img:
            surf.blit(img, (rect.x, rect.y))
        else:
            if self.btype == "plantacion_cafe":
                n_col = COFFEE_COL
            elif self.btype == "molino":
                n_col = (185, 135, 65)
            elif self.btype == "almacen":
                n_col = (120, 95, 65)
            elif self.btype == "mina_excavacion":
                n_col = (95, 100, 115)
            elif self.btype == "ganaderia":
                n_col = (148, 104, 58)
            elif self.btype == "herreria":
                n_col = (110, 72, 68)
            elif self.btype == "hospital":
                n_col = (225, 232, 240)
            elif self.btype == "mercado":
                n_col = (196, 154, 62)
            elif self.btype == "castillo":
                n_col = (128, 134, 146)
            else:
                n_col = NATIONS[self.nation_name]["color"]
            sec_col = NATIONS[self.nation_name]["secondary"]
            pygame.draw.rect(surf, n_col, rect, border_radius=6)
            pygame.draw.rect(surf, sec_col, rect, max(1, int(2 * zoom)), border_radius=6)
            if not self.constructed:
                pygame.draw.rect(surf, GOLD_COL, rect, 2, border_radius=6)

        if self.hit_flash > 0:
            pygame.draw.rect(surf, WHITE, rect.inflate(4, 4), 2, border_radius=6)

        if self.selected:
            pygame.draw.rect(surf, WHITE, rect.inflate(6, 6), 2, border_radius=8)
            if self.rally_pos and self.owner == "player":
                rx_s = int((self.rally_pos[0] - cam_x) * zoom)
                ry_s = int((self.rally_pos[1] - cam_y) * zoom)
                pygame.draw.line(surf, GOLD_COL, (sx, sy), (rx_s, ry_s), max(1, int(2 * zoom)))
                pygame.draw.circle(surf, GOLD_COL, (rx_s, ry_s), max(4, int(6 * zoom)), 2)

        if not self.constructed:
            bar_w = max(20, rect.width)
            ratio = max(0.0, min(1.0, self.build_progress / max(1, self.build_ticks_total)))
            pygame.draw.rect(surf, DARK_UI, (sx - bar_w // 2, rect.bottom - 6, bar_w, 5))
            pygame.draw.rect(surf, GOLD_COL, (sx - bar_w // 2, rect.bottom - 6, int(bar_w * ratio), 5))

        if zoom >= 0.85:
            if not self.constructed:
                tag = f"{int((self.build_progress / max(1, self.build_ticks_total)) * 100)}%"
                t_col = GOLD_COL
            elif self.training_queue:
                q0 = self.training_queue[0]
                pct = int((q0["progress"] / max(1, q0["total"])) * 100)
                tag = f"x{len(self.training_queue)} {pct}%"
                t_col = CYAN
            else:
                tag = self.LABELS.get(self.btype, "EDIF")
                t_col = WHITE
            t_surf = get_cached_text(FONT_XS, tag, t_col)
            badge = pygame.Rect(sx - t_surf.get_width() // 2 - 4, rect.bottom + 2, t_surf.get_width() + 8, 15)
            pygame.draw.rect(surf, (15, 20, 28), badge, border_radius=4)
            surf.blit(t_surf, (badge.x + 4, badge.y + 2))

        hp_w = max(14, rect.width)
        hp_ratio = max(0.0, self.hp / self.max_hp)
        pygame.draw.rect(surf, RED, (sx - hp_w // 2, rect.top - 8, hp_w, 4))
        pygame.draw.rect(surf, GREEN, (sx - hp_w // 2, rect.top - 8, int(hp_w * hp_ratio), 4))


class Unit:
    BASE_STATS = {
        "aldeano": {"name": "Aldeano", "cat": "civ", "hp": 85, "atk": 7, "speed": 2.5, "range": 145, "train_ticks": 110, "cost": {"alimentos": 50}},
        "milicia": {"name": "Miliciano", "cat": "inf", "hp": 115, "atk": 17, "speed": 2.1, "range": 40, "train_ticks": 135, "cost": {"alimentos": 55, "madera": 25}},
        "fusilero": {"name": "Fusilero Línea", "cat": "inf", "hp": 150, "atk": 26, "speed": 2.0, "range": 125, "train_ticks": 160, "cost": {"alimentos": 70, "oro": 40}},
        "caballeria": {"name": "Dragón Ligero", "cat": "cav", "hp": 190, "atk": 29, "speed": 3.3, "range": 38, "train_ticks": 175, "cost": {"alimentos": 85, "oro": 45}},
        "artilleria": {"name": "Cañón de Asedio", "cat": "art", "hp": 155, "atk": 55, "speed": 1.35, "range": 215, "train_ticks": 230, "cost": {"madera": 100, "oro": 80, "carbon": 40}},
        "barco": {"name": "Fragata de Guerra", "cat": "nav", "hp": 380, "atk": 48, "speed": 2.6, "range": 200, "train_ticks": 240, "cost": {"madera": 150, "oro": 90}},
        "heroe": {"name": "Héroe Nacional", "cat": "hero", "hp": 480, "atk": 48, "speed": 3.2, "range": 42, "train_ticks": 180, "cost": {}},
    }

    def __init__(self, utype, x, y, owner, nation_name, age_idx=0, bonus_mods=None):
        self.utype = utype
        self.x = float(x)
        self.y = float(y)
        self.owner = owner
        self.nation_name = nation_name
        ndata = NATIONS[nation_name]
        if utype == "unica":
            st = ndata["unique_unit"]
            self.name = st["name"]
        else:
            st = self.BASE_STATS[utype]
            self.name = ndata["hero"] if utype == "heroe" else st["name"]
        self.cat = st["cat"]
        mods = bonus_mods or {}
        age_bonus = 1.0 + age_idx * 0.12
        mult = 1.0
        if self.cat == "inf":
            mult = ndata["inf_mult"]
        elif self.cat == "cav":
            mult = ndata["cav_mult"]
        elif self.cat == "art":
            mult = ndata["art_mult"]
        elif self.cat == "nav":
            mult = ndata["nav_mult"]

        hp_mod = 1.0 + (mods.get("hp_bonus", 0.0) if self.utype != "aldeano" else 0.0)
        atk_mod = 1.0 + (mods.get("atk_bonus", 0.0) if self.utype != "aldeano" else 0.0)
        spd_mod = 1.0 + mods.get("speed_bonus", 0.0)

        self.max_hp = int(st["hp"] * age_bonus * hp_mod)
        self.hp = self.max_hp
        self.atk = int(st["atk"] * mult * age_bonus * atk_mod)
        self.speed = st["speed"] * (1.1 if self.cat == "cav" and mult > 1.2 else 1.0) * spd_mod
        self.range = st["range"]
        self.range2 = self.range * self.range
        self.radius = 18 if utype in ("artilleria", "barco", "heroe") else 14
        self.selected = False
        self.target_pos = None
        self.waypoint_queue = []
        self.target_node = None
        self.target_enemy = None
        self.target_building = None
        self.work_building = None
        self.ai_role = None
        self.cooldown = 0
        self.carry_type = None
        self.carry_amount = 0
        self.carry_cap = 50
        self.gather_timer = 0
        self.is_gathering = False
        self.is_hunting = False
        self.facing_left = False
        self.walk_phase = random.uniform(0, 6.28)
        self.is_moving = False
        self.hit_flash = 0
        self._last_alert_hp = self.hp

    def is_idle_villager(self):
        return (
            self.utype == "aldeano"
            and not self.target_node
            and not self.work_building
            and not self.target_building
            and not self.target_pos
            and not self.target_enemy
            and self.carry_amount == 0
        )

    def get_draw_radius(self, zoom=1.0):
        return max(4, int(self.radius * SPR_SCALE * zoom))

    def _get_aldeano_work_candidates(self):
        if not (self.is_gathering or self.is_hunting):
            return None
        frame_idx = int(self.walk_phase * 0.5) % 2
        if self.target_building and not self.target_building.constructed:
            bases = ["aldeano_construir", "aldeano_build", "aldeano_work"]
        elif self.target_node and self.target_node.amount > 0:
            node = self.target_node
            if node.is_animal:
                bases = ["aldeano_caza", "aldeano_cazador", "aldeano_animal"] if not node.dead else ["aldeano_recolectar", "aldeano_alimentos", "aldeano_gather"]
            elif node.rtype == "madera":
                bases = ["aldeano_madera", "aldeano_work"]
            elif node.rtype == "alimentos":
                bases = ["aldeano_recolectar", "aldeano_alimentos", "aldeano_gather"]
            else:
                bases = ["aldeano_mina", "aldeano_work"]
        elif self.work_building and self.work_building.constructed:
            if self.work_building.btype == "molino":
                bases = ["aldeano_recolectar", "aldeano_alimentos", "aldeano_gather"]
            elif self.work_building.btype == "mina_excavacion":
                bases = ["aldeano_mina", "aldeano_work"]
            else:
                bases = ["aldeano_recolectar", "aldeano_work"]
        else:
            return None

        candidates = []
        for b in bases:
            candidates.append(f"{b}_{frame_idx}")
            candidates.append(b)
        return candidates

    def get_portrait_sprite(self, size=(36, 36), age_idx=0):
        work_cands = self._get_aldeano_work_candidates() if self.utype == "aldeano" else None
        return resolve_unit_sprite(self.nation_name, self.utype, age_idx, size, flip_x=self.facing_left, work_candidates=work_cands)

    def is_water(self, x, y, game=None):
        if game is not None:
            return game.is_water_x(x)
        return 1760 <= x <= 2240

    def _dist2_to_building_edge(self, px, py, b):
        rect = b.get_rect()
        cx = max(rect.left, min(px, rect.right))
        cy = max(rect.top, min(py, rect.bottom))
        dx = px - cx
        dy = py - cy
        return dx * dx + dy * dy

    def get_blocker(self, nx, ny, game, ignore_building=None, ignore_node=None):
        min_clear = max(6.0, self.radius * 0.72)
        min_clear2 = min_clear * min_clear
        for b in game.buildings:
            if b.hp <= 0 or b is ignore_building or b.btype == "puente":
                continue
            half = b.get_rect().width * 0.5 + min_clear + 4
            if abs(nx - b.x) > half or abs(ny - b.y) > half:
                continue
            cur_d2 = self._dist2_to_building_edge(self.x, self.y, b)
            new_d2 = self._dist2_to_building_edge(nx, ny, b)
            if new_d2 < min_clear2 and new_d2 <= cur_d2 + 0.25:
                return b
        return None

    def _find_drop_building(self, game):
        best_b = None
        best_d2 = float("inf")
        for b in game.buildings:
            if game.are_allies(self.owner, b.owner) and b.hp > 0 and b.constructed and b.btype in ("metropoli", "almacen", "molino", "ganaderia", "mercado"):
                dx = b.x - self.x
                dy = b.y - self.y
                d2 = dx * dx + dy * dy
                if d2 < best_d2:
                    best_d2 = d2
                    best_b = b
        return best_b

    def flee_to_safety(self, game):
        safe_b = self._find_drop_building(game)
        if safe_b:
            self.target_pos = (safe_b.x + random.uniform(-35, 35), safe_b.y + random.uniform(-35, 35))
            self.waypoint_queue = []
            self.target_node = None
            self.work_building = None
            self.target_enemy = None

    def apply_unit_separation(self, game, slot_idx=0):
        if (game.frame_count + slot_idx) % 12 != 0:
            return
        min_dist = self.radius * 2.1
        min_dist2 = min_dist * min_dist
        sep_x = 0.0
        sep_y = 0.0
        checked = 0
        for other in game.units:
            if other is self or other.hp <= 0:
                continue
            dx = self.x - other.x
            dy = self.y - other.y
            if abs(dx) > min_dist or abs(dy) > min_dist:
                continue
            d2 = dx * dx + dy * dy
            if 0.01 < d2 < min_dist2:
                dist = math.sqrt(d2)
                push = ((min_dist - dist) / min_dist) * 0.95
                sep_x += (dx / dist) * push
                sep_y += (dy / dist) * push
                checked += 1
                if checked >= 2:
                    break
        if abs(sep_x) > 0.02 or abs(sep_y) > 0.02:
            tx_s = max(35.0, min(MAP_W - 35.0, self.x + sep_x))
            ty_s = max(35.0, min(MAP_H - 35.0, self.y + sep_y))
            if self.can_step(tx_s, ty_s, game):
                self.x, self.y = tx_s, ty_s

    def _perform_attack(self, enemy, game):
        dmg = self.atk
        if self.cat == "art" and isinstance(enemy, Building):
            dmg = int(dmg * 1.6)
        elif self.cat == "cav" and isinstance(enemy, Unit) and enemy.cat == "art":
            dmg = int(dmg * 1.35)
        for u in game.units:
            if game.are_allies(self.owner, u.owner) and u.utype == "heroe" and u.hp > 0:
                hx, hy = u.x - self.x, u.y - self.y
                if hx * hx + hy * hy <= 170 * 170:
                    dmg = int(dmg * 1.35)
                    break
        enemy.hp -= dmg
        enemy.hit_flash = 4
        self.cooldown = 50

        if isinstance(enemy, Unit) and enemy.utype == "aldeano" and enemy.hp > 0:
            if (game.frame_count + hash(id(enemy))) % 5 == 0:
                enemy.flee_to_safety(game)

        if self.cat == "art":
            game.add_projectile(self.x, self.y, enemy.x, enemy.y, 10, kind="cannon")
            if self.owner == "player":
                play_sfx(SFX_CANNON)
        elif self.range > 45:
            game.add_projectile(self.x, self.y, enemy.x, enemy.y, 9, kind="arrow")
            if self.owner == "player":
                play_sfx(SFX_SHOT)

        if enemy.hp <= 0 and self.owner == "player":
            game.xp += 22

    def update(self, game, slot_idx=0):
        self.is_moving = False
        self.is_gathering = False
        self.is_hunting = False
        if self.hit_flash > 0:
            self.hit_flash -= 1
        if self.hp < self._last_alert_hp:
            if self.owner == "player" or game.are_allies("player", self.owner):
                game.add_minimap_alert(self.x, self.y, "Tropas atacadas")
            self._last_alert_hp = self.hp

        prev_x, prev_y = self.x, self.y
        if self.cooldown > 0:
            self.cooldown -= 1

        if self.utype == "aldeano" and self.target_building:
            b = self.target_building
            if b.hp <= 0 or b.constructed:
                if b.constructed and b.btype in Building.WORK_OUTPUTS:
                    self.work_building = b
                self.target_building = None
            else:
                reach = b.get_draw_size(1.0) * 0.5 + self.radius + 18
                dx, dy = b.x - self.x, b.y - self.y
                if dx * dx + dy * dy > reach * reach:
                    self.move_towards(b.x, b.y, game, ignore_building=b)
                else:
                    self.facing_left = b.x < self.x
                    self.is_gathering = True
                    self.walk_phase += 0.14
                    b.advance_construction(game, 1)
                    if self.owner == "player" and self.gather_timer % 28 == 0:
                        play_gather_tick()
                    self.gather_timer += 1
                self.apply_unit_separation(game, slot_idx)
                return

        if self.utype == "aldeano" and (self.target_node or self.work_building or self.carry_amount > 0):
            if self.target_node and self.target_node.amount <= 0:
                old_type = self.target_node.rtype
                old_x, old_y = self.target_node.x, self.target_node.y
                self.target_node = None
                if self.owner == "player":
                    replacement = min(
                        (n for n in game.nodes if n.amount > 0 and n.rtype == old_type and game.is_pos_explored(n.x, n.y)),
                        key=lambda nd: (nd.x - old_x) ** 2 + (nd.y - old_y) ** 2,
                        default=None,
                    )
                    if replacement:
                        self.target_node = replacement

            has_work_source = (
                (self.target_node and self.target_node.amount > 0)
                or (self.work_building and self.work_building.hp > 0 and self.work_building.constructed)
            )
            if self.carry_amount >= self.carry_cap or (self.carry_amount > 0 and not has_work_source):
                drop_b = self._find_drop_building(game)
                if drop_b:
                    reach_m = drop_b.get_draw_size(1.0) * 0.5 + self.radius + 16
                    dx, dy = drop_b.x - self.x, drop_b.y - self.y
                    if dx * dx + dy * dy > reach_m * reach_m:
                        self.move_towards(drop_b.x, drop_b.y, game, ignore_building=drop_b)
                    else:
                        if self.carry_type and self.carry_amount > 0:
                            amt_delivered = self.carry_amount
                            r_deliv = self.carry_type
                            game.add_resource(self.owner, r_deliv, amt_delivered)
                            if self.owner == "player":
                                game.xp += 8
                                game.stats["resources_gathered"][r_deliv] = (
                                    game.stats["resources_gathered"].get(r_deliv, 0) + amt_delivered
                                )
                                game.add_floating_text(drop_b.x, drop_b.y - 24, f"+{amt_delivered} {r_deliv[:3].upper()}", GREEN)
                                play_gather_tick()
                        self.carry_amount = 0
                        self.carry_type = None
                self.apply_unit_separation(game, slot_idx)
                return

            if self.target_node and self.target_node.amount > 0:
                node = self.target_node
                if node.is_animal and not node.dead:
                    dx, dy = node.x - self.x, node.y - self.y
                    dist2 = dx * dx + dy * dy
                    if dist2 > self.range2:
                        self.move_towards(node.x, node.y, game, ignore_node=node)
                    else:
                        self.facing_left = node.x < self.x
                        self.is_hunting = True
                        self.walk_phase += 0.10
                        if self.cooldown <= 0:
                            shot_dmg = max(14, self.atk * 2)
                            node.hp -= shot_dmg
                            self.cooldown = 38
                            game.add_projectile(self.x, self.y, node.x, node.y, 9, kind="arrow")
                            if self.owner == "player":
                                play_sfx(SFX_SHOT)
                            if node.hp <= 0:
                                node.hp = 0
                                node.dead = True
                                self.gather_timer = 0
                                if self.owner == "player":
                                    game.xp += 12
                else:
                    reach_n = node.radius + self.radius + 12
                    dx, dy = node.x - self.x, node.y - self.y
                    if dx * dx + dy * dy > reach_n * reach_n:
                        self.move_towards(node.x, node.y, game, ignore_node=node)
                    else:
                        self.facing_left = node.x < self.x
                        self.is_gathering = True
                        self.gather_timer += 1
                        self.walk_phase += 0.14
                        if self.gather_timer >= 24:
                            self.gather_timer = 0
                            rtype = node.rtype
                            gain = 10
                            if rtype in ("oro", "plata"):
                                gain = int(gain * NATIONS[self.nation_name]["gold_mult"])
                            g_bonus = game.get_nation_bonuses(self.owner).get("gather_bonus", 0.0)
                            gain = max(1, int(round(gain * (1.0 + g_bonus))))
                            actual = min(gain, node.amount, self.carry_cap - self.carry_amount)
                            node.amount -= actual
                            if self.carry_type and self.carry_type != rtype and self.carry_amount > 0:
                                drop_b = self._find_drop_building(game)
                                if drop_b:
                                    game.add_resource(self.owner, self.carry_type, self.carry_amount)
                                self.carry_amount = 0
                            self.carry_type = rtype
                            self.carry_amount += actual
                            if self.owner == "player":
                                play_gather_tick()
                self.apply_unit_separation(game, slot_idx)
                return

            if self.work_building and self.work_building.hp > 0 and self.work_building.constructed:
                wb = self.work_building
                reach_w = wb.get_draw_size(1.0) * 0.5 + self.radius + 16
                dx, dy = wb.x - self.x, wb.y - self.y
                if dx * dx + dy * dy > reach_w * reach_w:
                    self.move_towards(wb.x, wb.y, game, ignore_building=wb)
                else:
                    self.facing_left = wb.x < self.x
                    self.is_gathering = True
                    self.gather_timer += 1
                    self.walk_phase += 0.14
                    if self.gather_timer >= 24:
                        self.gather_timer = 0
                        outputs = Building.WORK_OUTPUTS.get(wb.btype, ["alimentos"])
                        rtype = random.choice(outputs)
                        gain = 10
                        if rtype in ("oro", "plata"):
                            gain = int(gain * NATIONS[self.nation_name]["gold_mult"])
                        g_bonus = game.get_nation_bonuses(self.owner).get("gather_bonus", 0.0)
                        gain = max(1, int(round(gain * (1.0 + g_bonus))))
                        actual = min(gain, self.carry_cap - self.carry_amount)
                        if self.carry_type and self.carry_type != rtype and self.carry_amount > 0:
                            drop_b = self._find_drop_building(game)
                            if drop_b:
                                game.add_resource(self.owner, self.carry_type, self.carry_amount)
                            self.carry_amount = 0
                        self.carry_type = rtype
                        self.carry_amount += actual
                        if self.owner == "player":
                            play_gather_tick()
                self.apply_unit_separation(game, slot_idx)
                return

        if self.target_enemy:
            if self.target_enemy.hp <= 0 or not game.are_enemies(self.owner, self.target_enemy.owner):
                self.target_enemy = None
            else:
                self.facing_left = self.target_enemy.x < self.x
                dx, dy = self.target_enemy.x - self.x, self.target_enemy.y - self.y
                dist2 = dx * dx + dy * dy
                ign_b = self.target_enemy if isinstance(self.target_enemy, Building) else None
                if dist2 > self.range2:
                    self.move_towards(self.target_enemy.x, self.target_enemy.y, game, ignore_building=ign_b)
                elif self.cooldown <= 0:
                    self._perform_attack(self.target_enemy, game)
            self.apply_unit_separation(game, slot_idx)
            if self.owner == "player" and (int(self.x // FOG_CELL) != int(prev_x // FOG_CELL) or int(self.y // FOG_CELL) != int(prev_y // FOG_CELL)):
                game.mark_fog_dirty()
            return

        if self.utype != "aldeano" and (game.frame_count + slot_idx) % 20 == 0:
            scan_r = self.range + 65
            scan_r2 = scan_r * scan_r
            best_target = None
            best_score = float("inf")
            for e in game.units:
                if game.are_enemies(self.owner, e.owner) and e.hp > 0:
                    dx = e.x - self.x
                    dy = e.y - self.y
                    if abs(dx) <= scan_r and abs(dy) <= scan_r:
                        d2 = dx * dx + dy * dy
                        if d2 <= scan_r2 and d2 * 0.85 < best_score:
                            best_score = d2 * 0.85
                            best_target = e
            if best_target is None:
                for b in game.buildings:
                    if game.are_enemies(self.owner, b.owner) and b.hp > 0:
                        dx = b.x - self.x
                        dy = b.y - self.y
                        if abs(dx) <= scan_r and abs(dy) <= scan_r:
                            d2 = dx * dx + dy * dy
                            if d2 <= scan_r2 and d2 * 1.1 < best_score:
                                best_score = d2 * 1.1
                                best_target = b
            if best_target is not None:
                self.target_enemy = best_target

        if self.target_pos:
            tx, ty = self.target_pos
            dx, dy = tx - self.x, ty - self.y
            if dx * dx + dy * dy > 36:
                self.move_towards(tx, ty, game)
            else:
                if self.waypoint_queue:
                    self.target_pos = self.waypoint_queue.pop(0)
                else:
                    self.target_pos = None

        self.apply_unit_separation(game, slot_idx)

        if self.owner == "player" and (int(self.x // FOG_CELL) != int(prev_x // FOG_CELL) or int(self.y // FOG_CELL) != int(prev_y // FOG_CELL)):
            game.mark_fog_dirty()

    def can_step(self, nx, ny, game, ignore_building=None, ignore_node=None):
        if nx < 30 or nx > MAP_W - 30 or ny < 30 or ny > MAP_H - 30:
            return False
        if self.get_blocker(nx, ny, game, ignore_building=ignore_building, ignore_node=ignore_node) is not None:
            return False
        if self.utype == "barco":
            return self.is_water(nx, ny, game)
        on_bridge = game.is_on_bridge(nx, ny)
        return (not self.is_water(nx, ny, game)) or on_bridge

    def move_towards(self, tx, ty, game, ignore_building=None, ignore_node=None):
        if abs(tx - self.x) > 1.5:
            self.facing_left = tx < self.x
        ang = math.atan2(ty - self.y, tx - self.x)
        nx = self.x + math.cos(ang) * self.speed
        ny = self.y + math.sin(ang) * self.speed

        blocker = self.get_blocker(nx, ny, game, ignore_building=ignore_building, ignore_node=ignore_node)
        if isinstance(blocker, Building) and game.are_enemies(self.owner, blocker.owner) and self.utype != "aldeano":
            self.target_enemy = blocker
            return

        if self.can_step(nx, ny, game, ignore_building=ignore_building, ignore_node=ignore_node):
            self.x, self.y = nx, ny
            self.is_moving = True
            self.walk_phase += 0.14
            return

        for offset in (0.65, -0.65, 1.25, -1.25, math.pi):
            sx_try = self.x + math.cos(ang + offset) * self.speed
            sy_try = self.y + math.sin(ang + offset) * self.speed
            if self.can_step(sx_try, sy_try, game, ignore_building=ignore_building, ignore_node=ignore_node):
                self.x, self.y = sx_try, sy_try
                self.is_moving = True
                self.walk_phase += 0.14
                return

    def draw(self, surf, cam_x, cam_y, zoom=1.0, age_idx=0):
        sx, sy = int((self.x - cam_x) * zoom), int((self.y - cam_y) * zoom)
        r_vis = self.get_draw_radius(zoom)
        if not (-r_vis - 24 <= sx <= surf.get_width() + r_vis + 24 and -r_vis - 24 <= sy <= surf.get_height() + r_vis + 24):
            return
        n_col = NATIONS[self.nation_name]["color"]
        sec_col = NATIONS[self.nation_name]["secondary"]

        ring_w = max(1, int(2 * zoom))
        ring_col = n_col if self.owner == "player" else RED
        pygame.draw.circle(surf, ring_col, (sx, sy + max(1, int(2 * zoom))), r_vis, ring_w)

        if self.selected:
            pygame.draw.circle(surf, GREEN, (sx, sy + max(1, int(2 * zoom))), r_vis + max(2, int(5 * zoom)), ring_w)
            if self.target_pos:
                tx, ty = int((self.target_pos[0] - cam_x) * zoom), int((self.target_pos[1] - cam_y) * zoom)
                pygame.draw.line(surf, CYAN, (sx, sy), (tx, ty), max(1, int(2 * zoom)))

        u_size = (r_vis * 2 + max(4, int(10 * zoom)), r_vis * 2 + max(4, int(10 * zoom)))
        work_cands = self._get_aldeano_work_candidates() if self.utype == "aldeano" else None
        img = resolve_unit_sprite(self.nation_name, self.utype, age_idx, u_size, flip_x=self.facing_left, work_candidates=work_cands)

        if img:
            rect_img = img.get_rect(center=(sx, sy))
            surf.blit(img, rect_img)
        else:
            inner_r = max(2, r_vis - max(1, int(2 * zoom)))
            pygame.draw.circle(surf, n_col, (sx, sy), inner_r)
            if zoom >= 0.85:
                pygame.draw.circle(surf, sec_col, (sx, sy), inner_r, ring_w)

        if self.hit_flash > 0:
            pygame.draw.circle(surf, WHITE, (sx, sy), r_vis + 2, 2)

        if self.owner == "player" and self.utype == "aldeano":
            if self.carry_amount >= self.carry_cap:
                badge = get_cached_text(FONT_XS, "MAX", GREEN)
                surf.blit(badge, (sx - badge.get_width() // 2, sy - r_vis - 22))
            elif self.carry_amount > 0:
                badge_col = GOLD_COL
                pygame.draw.circle(surf, badge_col, (sx + r_vis - 2, sy - r_vis + 2), max(3, int(5 * zoom)))
            elif self.is_idle_villager() and zoom >= 0.78:
                idle_t = get_cached_text(FONT_XS, "Z", GOLD_COL)
                surf.blit(idle_t, (sx - idle_t.get_width() // 2, sy - r_vis - 21))

        hp_w = max(14, int((r_vis + 8) * (0.85 if zoom < 1.0 else 1.0)))
        hp_ratio = max(0.0, self.hp / self.max_hp)
        pygame.draw.rect(surf, RED, (sx - hp_w // 2, sy - r_vis - 9, hp_w, 4))
        pygame.draw.rect(surf, GREEN, (sx - hp_w // 2, sy - r_vis - 9, int(hp_w * hp_ratio), 4))


# ==========================================
# CLASE PRINCIPAL DEL JUEGO
# ==========================================
class Game:
    def __init__(self):
        self.state = "menu"
        self.selected_region = "Todas"
        self.player_nation = "Venezuela"
        self.map_biome = "Continental"
        self.map_layout = "con_rio"
        self.difficulty = "Normal"
        self.ai_count = 2
        self.ai_configs = [
            {"nation": "España", "stance": "enemy"},
            {"nation": "Gran Colombia", "stance": "enemy"},
            {"nation": "Francia", "stance": "enemy"},
            {"nation": "Portugal", "stance": "ally"},
            {"nation": "Japón", "stance": "enemy"},
            {"nation": "China Qing", "stance": "enemy"},
            {"nation": "Etiopía", "stance": "ally"},
            {"nation": "Argentina", "stance": "enemy"},
        ]
        self.custom_seed = None
        self.current_seed = 0
        self.villager_tab = "eco"
        self.modal_tab = "cards"
        self.control_groups = {1: [], 2: [], 3: [], 4: []}
        self.assign_group_mode = False

        self.menu_scroll = 0
        self.menu_scroll_start = 0
        self.biome_btns = []
        self.layout_btns = []
        self.diff_btns = []
        self.region_btns = []
        self.nation_cards = []
        self.ai_count_btns = []
        self.ai_slot_btns = []
        self.btn_new_seed = None
        self.btn_start = None
        self.btn_load_save = None
        self.btn_restart = None
        self.minimap_rect = None
        self.quick_btns = []
        self.group_btns = []
        self.cam_btns = []
        self.zoom_btns = []
        self.action_btns = []
        self.card_btns = []
        self.tech_btns = []
        self.modal_tab_btns = []
        self.btn_close_modal = None
        self.order_marker = None
        self.pointer_pos = (0, 0)
        self.touch_down_pos = None
        self.touch_moved_far = False
        self.edge_pan_margin = 42 if IS_MOBILE else 30
        self.edge_pan_speed = 10.5

        # Multitáctil (pinch zoom) y doble toque
        self.active_fingers = {}
        self.pinch_prev_dist = None
        self.last_tap_time = 0.0
        self.last_tap_utype = None

        # Alertas de minimapa y textos flotantes
        self.minimap_alerts = []
        self._last_alert_notify_ts = 0.0
        self.floating_texts = []
        self.last_autosave_ts = time.monotonic()

        self.ground_tiles = []
        self.water_tiles = []
        self.ground_grid = None
        self.water_grid = None
        self.scaled_tile_cache = {}
        self.tile_size = 224
        self.river_x0 = 1760
        self.river_x1 = 2240
        self.bridge_ys = (680, 1920)
        self.frame_count = 0
        self.zoom = 1.0
        self.min_zoom = 0.72
        self.max_zoom = 1.50
        self.fog_dirty = True
        self._fog_surf = None
        self._fog_grid_surf = None
        self._tint_surf = None
        self._tint_key = None
        self._mm_cached = None
        self.time_of_day = 0.25
        self.weather_mode = "sol"
        self.weather_timer = 0
        self.weather_particles = []
        self.researched_techs = {"player": set()}
        self.stats = {
            "buildings_built": 0,
            "army_trained": 0,
            "unit_usage": {},
            "resources_gathered": {"alimentos": 0, "madera": 0, "piedra": 0, "oro": 0, "plata": 0, "carbon": 0},
        }
        self.reset_match(use_new_seed=True)

    def add_minimap_alert(self, wx, wy, reason=""):
        now = time.monotonic()
        for al in self.minimap_alerts:
            if math.hypot(al[0] - wx, al[1] - wy) < 260 and al[2] > now:
                al[2] = now + 4.0
                return
        self.minimap_alerts.append([float(wx), float(wy), now + 4.0])
        if len(self.minimap_alerts) > 6:
            self.minimap_alerts.pop(0)
        if reason and (now - self._last_alert_notify_ts) > 5.5:
            self._last_alert_notify_ts = now
            self.notify(f"¡Alerta! {reason}")

    def add_floating_text(self, wx, wy, text, col=GREEN):
        if len(self.floating_texts) >= 18:
            self.floating_texts.pop(0)
        self.floating_texts.append([float(wx), float(wy), text, col, 36])

    def has_river(self):
        return self.map_layout == "con_rio" and self.river_x1 > self.river_x0

    def get_biome_colors(self):
        b = MAP_BIOMES.get(self.map_biome, MAP_BIOMES["Continental"])
        return b["ground"], b["ground_alt"], b["water"], b["shore"], b["bridge"]

    def _allowed_weather_modes(self):
        if self.map_biome == "Nieve":
            return ["sol", "nieve"]
        return ["sol", "lluvia"]

    def _init_weather_particles(self):
        self.weather_particles = []
        count = 5 if IS_MOBILE else 14
        for _ in range(count):
            self.weather_particles.append([
                random.uniform(0, 1.0),
                random.uniform(0, 1.0),
                random.uniform(0.8, 1.3),
            ])

    def get_day_phase_info(self):
        t = self.time_of_day % 1.0
        if t < 0.55:
            return "Día", 0.0, (255, 220, 130)
        if t < 0.68:
            k = (t - 0.55) / 0.13
            return "Atardecer", 0.14 * k, (245, 130, 60)
        if t < 0.90:
            return "Noche", 0.24, (18, 28, 65)
        k = (t - 0.90) / 0.10
        return "Amanecer", 0.24 * (1.0 - k), (255, 185, 110)

    def update_weather_and_time(self):
        self.time_of_day = (self.time_of_day + (1.0 / DAY_CYCLE_FRAMES)) % 1.0
        allowed = self._allowed_weather_modes()
        if self.weather_mode not in allowed:
            self.weather_mode = allowed[0]
        self.weather_timer += 1
        if self.weather_timer >= WEATHER_CHANGE_INTERVAL:
            self.weather_timer = 0
            candidates = [m for m in allowed if m != self.weather_mode]
            if candidates:
                self.weather_mode = random.choice(candidates)
                self.notify(f"Cambio de clima: {WEATHER_LABELS[self.weather_mode]}")

        if self.weather_mode == "sol" or not self.weather_particles:
            return

        if self.weather_mode == "lluvia":
            vx, vy = -0.003, 0.032
        else:
            vx, vy = 0.0018, 0.008

        for p in self.weather_particles:
            p[0] += vx * p[2]
            p[1] += vy * p[2]
            if p[1] > 1.02:
                p[1] = -0.02
                p[0] = random.uniform(-0.05, 1.05)
            if p[0] < -0.06:
                p[0] = 1.04
            elif p[0] > 1.06:
                p[0] = -0.04

    def update_edge_pan(self):
        if self.state != "play" or self.winner or self.show_metropolis_modal:
            return
        if len(self.active_fingers) >= 2:
            return
        if self.selecting_box or not pygame.mouse.get_pressed()[0]:
            return
        if not self.dragging_map:
            return

        mx, my = self.pointer_pos
        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        if my <= TOP_BAR_H or my >= view_h or mx < 0 or mx > SCREEN_W:
            return

        margin = self.edge_pan_margin
        vx = 0.0
        vy = 0.0

        if mx < margin:
            ratio = (margin - mx) / max(1, margin)
            vx = -self.edge_pan_speed * (0.45 + 0.55 * ratio) / self.zoom
        elif mx > SCREEN_W - margin:
            ratio = (mx - (SCREEN_W - margin)) / max(1, margin)
            vx = self.edge_pan_speed * (0.45 + 0.55 * ratio) / self.zoom

        if my < TOP_BAR_H + margin:
            ratio = ((TOP_BAR_H + margin) - my) / max(1, margin)
            vy = -self.edge_pan_speed * (0.45 + 0.55 * ratio) / self.zoom
        elif my > view_h - margin:
            ratio = (my - (view_h - margin)) / max(1, margin)
            vy = self.edge_pan_speed * (0.45 + 0.55 * ratio) / self.zoom

        if vx != 0.0 or vy != 0.0:
            self.touch_moved_far = True
            self.cam_x += vx
            self.cam_y += vy
            self.clamp_camera()
            self.mark_fog_dirty()

    def handle_finger_down(self, event):
        fid = getattr(event, "finger_id", 0)
        nx = getattr(event, "x", 0.5)
        ny = getattr(event, "y", 0.5)
        self.active_fingers[fid] = (nx * SCREEN_W, ny * SCREEN_H)
        if len(self.active_fingers) >= 2:
            pts = list(self.active_fingers.values())
            self.pinch_prev_dist = max(1.0, math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]))
            self.dragging_map = False
            self.touch_moved_far = True

    def handle_finger_motion(self, event):
        fid = getattr(event, "finger_id", 0)
        nx = getattr(event, "x", 0.5)
        ny = getattr(event, "y", 0.5)
        self.active_fingers[fid] = (nx * SCREEN_W, ny * SCREEN_H)
        if len(self.active_fingers) >= 2 and self.state == "play" and not self.winner and not self.show_metropolis_modal:
            pts = list(self.active_fingers.values())
            dist = max(1.0, math.hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1]))
            if self.pinch_prev_dist and self.pinch_prev_dist > 1.0:
                ratio = dist / self.pinch_prev_dist
                if abs(ratio - 1.0) > 0.015:
                    mid = ((pts[0][0] + pts[1][0]) * 0.5, (pts[0][1] + pts[1][1]) * 0.5)
                    self.set_zoom(self.zoom * ratio, anchor_screen=mid, silent=True)
                    self.pinch_prev_dist = dist

    def handle_finger_up(self, event):
        fid = getattr(event, "finger_id", 0)
        self.active_fingers.pop(fid, None)
        if len(self.active_fingers) < 2:
            self.pinch_prev_dist = None

    def draw_weather_and_lighting(self, view_h):
        phase_name, tint_strength, tint_col = self.get_day_phase_info()
        if not IS_MOBILE and tint_strength > 0.02:
            alpha_val = int(tint_strength * 255)
            key = (SCREEN_W, view_h, tint_col, alpha_val)
            if self._tint_key != key or self._tint_surf is None:
                s = pygame.Surface((SCREEN_W, view_h))
                s.fill(tint_col)
                s.set_alpha(alpha_val)
                self._tint_surf = s
                self._tint_key = key
            SCREEN.blit(self._tint_surf, (0, 0))

        if self.weather_mode == "sol" or not self.weather_particles:
            return phase_name

        if self.weather_mode == "lluvia":
            for p in self.weather_particles:
                px = int(p[0] * SCREEN_W)
                py = int(p[1] * view_h)
                if 0 <= px <= SCREEN_W and 0 <= py <= view_h:
                    pygame.draw.line(SCREEN, (155, 205, 255), (px, py), (px - 3, py + 10), 1)
        elif self.weather_mode == "nieve":
            for p in self.weather_particles:
                px = int(p[0] * SCREEN_W)
                py = int(p[1] * view_h)
                if 0 <= px <= SCREEN_W and 0 <= py <= view_h:
                    pygame.draw.circle(SCREEN, WHITE, (px, py), 2)
        return phase_name

    def _init_fog_grid(self):
        self.fog_cols = math.ceil(MAP_W / FOG_CELL)
        self.fog_rows = math.ceil(MAP_H / FOG_CELL)
        self.explored = [[False] * self.fog_cols for _ in range(self.fog_rows)]
        self.visible = [[False] * self.fog_cols for _ in range(self.fog_rows)]
        self.fog_darkness = [[1.0] * self.fog_cols for _ in range(self.fog_rows)]
        self._fog_grid_surf = pygame.Surface((self.fog_cols, self.fog_rows))
        self._fog_surf = None
        self.fog_dirty = True

    def update_fog(self):
        if not hasattr(self, "fog_darkness") or len(self.fog_darkness) != self.fog_rows:
            self._init_fog_grid()

        if self.fog_dirty:
            for r in range(self.fog_rows):
                row_v = self.visible[r]
                for c in range(self.fog_cols):
                    row_v[c] = False

            vision_sources = [
                (u.x, u.y, 3 if u.utype in ("caballeria", "heroe") else 2)
                for u in self.units if u.hp > 0 and self.are_allies("player", u.owner)
            ] + [
                (b.x, b.y, 4 if b.btype in ("castillo", "torre", "metropoli") else 3)
                for b in self.buildings if b.hp > 0 and self.are_allies("player", b.owner)
            ]

            for vx, vy, rad in vision_sources:
                cc = int(vx // FOG_CELL)
                rr = int(vy // FOG_CELL)
                r2 = rad * rad
                for dr in range(-rad, rad + 1):
                    nr = rr + dr
                    if 0 <= nr < self.fog_rows:
                        for dc in range(-rad, rad + 1):
                            nc = cc + dc
                            if 0 <= nc < self.fog_cols and dr * dr + dc * dc <= r2:
                                self.visible[nr][nc] = True
                                self.explored[nr][nc] = True
            self.fog_dirty = False

        any_changing = False
        for r in range(self.fog_rows):
            row_v = self.visible[r]
            row_e = self.explored[r]
            row_d = self.fog_darkness[r]
            for c in range(self.fog_cols):
                if row_v[c]:
                    target = 0.0
                elif row_e[c]:
                    target = 0.42
                else:
                    target = 1.0

                cur = row_d[c]
                diff = target - cur
                if abs(diff) > 0.04:
                    row_d[c] = cur + diff * 0.35
                    any_changing = True
                else:
                    row_d[c] = target

        if any_changing:
            self._fog_surf = None

    def _rebuild_fog_surface(self, view_h, z):
        if self._fog_grid_surf is None or self._fog_grid_surf.get_size() != (self.fog_cols, self.fog_rows):
            self._fog_grid_surf = pygame.Surface((self.fog_cols, self.fog_rows))

        dark_col = (10, 13, 18)
        clear_col = (0, 255, 0)
        set_px = self._fog_grid_surf.set_at
        for r in range(self.fog_rows):
            row_d = self.fog_darkness[r]
            for c in range(self.fog_cols):
                d = row_d[c]
                if d >= 0.78:
                    col = dark_col
                elif d >= 0.35:
                    col = dark_col if ((r + c) & 1 == 0 or d >= 0.58) else clear_col
                elif d >= 0.14:
                    col = dark_col if ((r + c) & 3 == 0) else clear_col
                else:
                    col = clear_col
                set_px((c, r), col)

        self._fog_grid_surf.set_colorkey(clear_col)
        scaled_w = max(1, int(self.fog_cols * FOG_CELL * z))
        scaled_h = max(1, int(self.fog_rows * FOG_CELL * z))
        self._fog_surf = pygame.transform.scale(self._fog_grid_surf, (scaled_w, scaled_h))
        self._fog_surf.set_colorkey(clear_col)

    def draw_fog_layer(self, view_h, z):
        if self._fog_surf is None:
            self._rebuild_fog_surface(view_h, z)
        ox = -int(self.cam_x * z)
        oy = -int(self.cam_y * z)
        prev_clip = SCREEN.get_clip()
        SCREEN.set_clip(pygame.Rect(0, 0, SCREEN_W, view_h))
        SCREEN.blit(self._fog_surf, (ox, oy))
        SCREEN.set_clip(prev_clip)

    def get_owner_nation(self, owner):
        if owner == "player":
            return self.player_nation
        if owner.startswith("ai_"):
            idx = int(owner.split("_")[1])
            if 0 <= idx < len(self.ai_configs):
                return self.ai_configs[idx]["nation"]
        return self.player_nation

    def get_nation_bonuses(self, owner):
        n_name = self.get_owner_nation(owner)
        tree = get_nation_tech_tree(n_name)
        done = self.researched_techs.get(owner, set())
        atk_b = 0.0
        hp_b = 0.0
        spd_b = 0.0
        gather_b = 0.0
        for tech in tree:
            if tech["id"] in done:
                atk_b += tech.get("atk_bonus", 0.0)
                hp_b += tech.get("hp_bonus", 0.0)
                spd_b += tech.get("speed_bonus", 0.0)
                gather_b += tech.get("gather_bonus", 0.0)

        has_smithy = any(
            b.owner == owner and b.btype == "herreria" and b.constructed and b.hp > 0
            for b in self.buildings
        )
        if has_smithy:
            atk_b += 0.15
            hp_b += 0.10

        return {
            "atk_bonus": atk_b,
            "hp_bonus": hp_b,
            "speed_bonus": spd_b,
            "gather_bonus": gather_b,
        }

    def apply_owner_upgrades_to_existing_units(self, owner):
        mods = self.get_nation_bonuses(owner)
        age_val = self.age.get(owner, 0)
        n_name = self.get_owner_nation(owner)
        ndata = NATIONS[n_name]
        age_bonus = 1.0 + age_val * 0.12
        for u in self.units:
            if u.owner == owner and u.hp > 0 and u.utype != "aldeano":
                st = ndata["unique_unit"] if u.utype == "unica" else Unit.BASE_STATS[u.utype]
                mult = 1.0
                if u.cat == "inf":
                    mult = ndata["inf_mult"]
                elif u.cat == "cav":
                    mult = ndata["cav_mult"]
                elif u.cat == "art":
                    mult = ndata["art_mult"]
                elif u.cat == "nav":
                    mult = ndata["nav_mult"]
                old_max = max(1, u.max_hp)
                hp_ratio = min(1.0, u.hp / old_max)
                u.max_hp = int(st["hp"] * age_bonus * (1.0 + mods.get("hp_bonus", 0.0)))
                u.hp = max(1, int(u.max_hp * hp_ratio))
                u.atk = int(st["atk"] * mult * age_bonus * (1.0 + mods.get("atk_bonus", 0.0)))
                u.speed = st["speed"] * (1.1 if u.cat == "cav" and mult > 1.2 else 1.0) * (1.0 + mods.get("speed_bonus", 0.0))

    def on_building_completed(self, building):
        if building.btype == "herreria":
            self.apply_owner_upgrades_to_existing_units(building.owner)
        elif building.btype == "ganaderia":
            self.spawn_livestock_for_ranch(building)
            self.spawn_livestock_for_ranch(building)

    def spawn_livestock_for_ranch(self, ranch):
        cur_animals = sum(1 for n in self.nodes if n.home_building is ranch and n.amount > 0)
        if cur_animals >= 3:
            return
        kind = "vaca" if cur_animals % 2 == 0 else "cochino"
        ang = random.uniform(0, math.tau)
        dist = random.uniform(55, 115)
        ax = max(70.0, min(MAP_W - 70.0, ranch.x + math.cos(ang) * dist))
        ay = max(70.0, min(MAP_H - 70.0, ranch.y + math.sin(ang) * dist))
        if self.is_water_x(ax):
            ax = ranch.x - 75.0
        node = ResourceNode(
            "alimentos", ax, ay,
            amount=650,
            variant=kind,
            is_animal=True,
            livestock_kind=kind,
            home_building=ranch,
        )
        self.nodes.append(node)

    def market_exchange(self, give_type, receive_type="oro", give_amt=100):
        if give_type == receive_type:
            self.notify("Elige recursos distintos para intercambiar.")
            return False
        has_market = any(
            b.owner == "player" and b.btype == "mercado" and b.constructed and b.hp > 0
            for b in self.buildings
        )
        if not has_market:
            self.notify("Construye un Mercado primero para intercambiar recursos.")
            return False
        if self.resources["player"].get(give_type, 0) < give_amt:
            self.notify(f"No tienes {give_amt} de {give_type}.")
            return False
        gain_amt = int(give_amt * 0.70)
        self.resources["player"][give_type] -= give_amt
        self.add_resource("player", receive_type, gain_amt)
        self.xp += 10
        play_sfx(SFX_CLICK)
        self.notify(f"Mercado: -{give_amt} {give_type[:4]} -> +{gain_amt} {receive_type[:4]}.")
        return True

    def research_tech(self, tech):
        tid = tech["id"]
        done = self.researched_techs.setdefault("player", set())
        if tid in done:
            self.notify("Tecnología ya investigada.")
            return False
        req_age = tech.get("req_age", 0)
        if self.age["player"] < req_age:
            self.notify(f"Requiere {AGES[req_age]}.")
            return False
        if self.xp < tech["xp_cost"]:
            self.notify("XP insuficiente para investigar.")
            return False
        self.xp -= tech["xp_cost"]
        done.add(tid)
        self.apply_owner_upgrades_to_existing_units("player")
        play_sfx(SFX_AGE)
        self.notify(f"¡Investigado: {tech['name']}!")
        return True

    def assign_control_group(self, group_idx):
        sel_u, _ = self.get_selected()
        if not sel_u:
            self.notify(f"Selecciona unidades antes de asignar a G{group_idx}.")
            return
        self.control_groups[group_idx] = list(sel_u)
        self.assign_group_mode = False
        play_sfx(SFX_CLICK)
        self.notify(f"Grupo G{group_idx} asignado ({len(sel_u)}).")

    def recall_control_group(self, group_idx):
        alive = [u for u in self.control_groups.get(group_idx, []) if u.hp > 0 and u in self.units]
        self.control_groups[group_idx] = alive
        if not alive:
            self.notify(f"Grupo G{group_idx} vacío.")
            return
        self.clear_selection()
        for u in alive:
            u.selected = True
        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        self.cam_x = alive[0].x - (SCREEN_W / self.zoom) * 0.5
        self.cam_y = alive[0].y - (view_h / self.zoom) * 0.5
        self.clamp_camera()
        self.mark_fog_dirty()
        play_sfx(SFX_CLICK)
        self.notify(f"Grupo G{group_idx} ({len(alive)}).")

    def stop_selected_units(self):
        sel_u, _ = self.get_selected()
        if not sel_u:
            self.notify("Selecciona unidades para detener.")
            return
        for u in sel_u:
            u.target_pos = None
            u.waypoint_queue = []
            u.target_enemy = None
            if u.utype == "aldeano":
                u.target_node = None
                u.work_building = None
                u.target_building = None
        play_sfx(SFX_CLICK)
        self.notify(f"{len(sel_u)} unidades detenidas.")

    def attack_advance_selected(self):
        sel_u, _ = self.get_selected()
        if not sel_u:
            self.notify("Selecciona tropas para avanzar.")
            return
        enemy_b = next(
            (b for b in self.buildings if self.are_enemies("player", b.owner) and b.hp > 0 and self.is_pos_explored(b.x, b.y)),
            None,
        )
        if enemy_b:
            tx, ty = enemy_b.x, enemy_b.y
            msg = f"Avanzando hacia {enemy_b.name}."
        else:
            view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
            tx = self.cam_x + (SCREEN_W / self.zoom) * 0.5
            ty = self.cam_y + (view_h / self.zoom) * 0.5
            msg = "Avanzando al centro de la pantalla."
        for i, u in enumerate(sel_u):
            ox, oy = (i % 4 - 1.5) * 28, (i // 4 - 1.5) * 28
            px = max(40.0, min(MAP_W - 40.0, tx + ox))
            py = max(40.0, min(MAP_H - 40.0, ty + oy))
            u.waypoint_queue = self.plan_route_waypoints(u.x, u.y, px, py)
            u.target_pos = u.waypoint_queue.pop(0)
            u.target_enemy = None
        self.set_order_marker(tx, ty, RED)
        play_sfx(SFX_CLICK)
        self.notify(msg)

    def has_saved_game(self):
        return os.path.exists(SAVE_FILE)

    def save_game(self, silent=True):
        if self.state != "play" or self.winner:
            return False
        try:
            data = {
                "player_nation": self.player_nation,
                "map_biome": self.map_biome,
                "map_layout": self.map_layout,
                "difficulty": self.difficulty,
                "ai_count": self.ai_count,
                "ai_configs": self.ai_configs,
                "current_seed": self.current_seed,
                "custom_seed": self.custom_seed,
                "resources": self.resources,
                "age": self.age,
                "xp": self.xp,
                "used_cards": list(self.used_cards),
                "researched_techs": {k: list(v) for k, v in self.researched_techs.items()},
                "stats": self.stats,
                "cam_x": self.cam_x,
                "cam_y": self.cam_y,
                "zoom": self.zoom,
                "time_of_day": self.time_of_day,
                "weather_mode": self.weather_mode,
                "river_x0": self.river_x0,
                "river_x1": self.river_x1,
                "bridge_ys": list(self.bridge_ys),
                "explored": self.explored,
                "buildings": [
                    {
                        "btype": b.btype, "x": b.x, "y": b.y, "owner": b.owner,
                        "nation_name": b.nation_name, "hp": b.hp,
                        "constructed": b.constructed, "build_progress": b.build_progress,
                        "training_queue": b.training_queue,
                        "rally_pos": list(b.rally_pos) if b.rally_pos else None,
                    }
                    for b in self.buildings if b.hp > 0
                ],
                "units": [
                    {
                        "utype": u.utype, "x": u.x, "y": u.y, "owner": u.owner,
                        "nation_name": u.nation_name, "hp": u.hp,
                        "carry_type": u.carry_type, "carry_amount": u.carry_amount,
                        "target_pos": list(u.target_pos) if u.target_pos else None,
                        "ai_role": u.ai_role,
                    }
                    for u in self.units if u.hp > 0
                ],
                "nodes": [
                    {
                        "rtype": n.rtype, "x": n.x, "y": n.y, "amount": n.amount,
                        "max_amount": n.max_amount, "variant": n.variant,
                        "is_animal": n.is_animal, "livestock_kind": n.livestock_kind,
                        "hp": n.hp, "dead": n.dead,
                    }
                    for n in self.nodes if n.amount > 0
                ],
            }
            with open(TEMP_SAVE_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f)
            os.replace(TEMP_SAVE_FILE, SAVE_FILE)
            self.last_autosave_ts = time.monotonic()
            if not silent:
                self.notify("Partida guardada.")
            return True
        except Exception:
            try:
                if os.path.exists(TEMP_SAVE_FILE):
                    os.remove(TEMP_SAVE_FILE)
            except Exception:
                pass
            return False

    def load_game(self):
        if not self.has_saved_game():
            return False
        try:
            with open(SAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.player_nation = data.get("player_nation", "Venezuela")
            self.map_biome = data.get("map_biome", "Continental")
            if self.map_biome not in MAP_BIOMES:
                self.map_biome = "Continental"
            self.map_layout = data.get("map_layout", "con_rio")
            if self.map_layout not in ("con_rio", "sin_rio"):
                self.map_layout = "con_rio"
            self.difficulty = data.get("difficulty", "Normal")
            if self.difficulty not in DIFFICULTIES:
                self.difficulty = "Normal"
            self.ai_count = int(data.get("ai_count", 2))
            self.ai_configs = data.get("ai_configs", self.ai_configs)
            self.current_seed = int(data.get("current_seed", 12345))
            self.custom_seed = data.get("custom_seed", None)
            self.resources = data.get("resources", {})
            self.age = data.get("age", {"player": 0})
            self.xp = int(data.get("xp", 120))
            self.used_cards = set(data.get("used_cards", []))
            self.researched_techs = {k: set(v) for k, v in data.get("researched_techs", {"player": []}).items()}
            self.stats = data.get("stats", self.stats)
            self.time_of_day = float(data.get("time_of_day", 0.25)) % 1.0
            w_saved = data.get("weather_mode", "sol")
            allowed = self._allowed_weather_modes()
            self.weather_mode = w_saved if w_saved in allowed else allowed[0]
            self._init_weather_particles()
            self.river_x0 = int(data.get("river_x0", 1760))
            self.river_x1 = int(data.get("river_x1", 2240))
            b_ys = data.get("bridge_ys", [680, 1920])
            self.bridge_ys = tuple(int(y) for y in b_ys) if b_ys else ()
            self.zoom = float(data.get("zoom", 1.0))
            self.cam_x = float(data.get("cam_x", 0.0))
            self.cam_y = float(data.get("cam_y", 0.0))
            self.winner = None
            self.build_mode = None
            self.villager_tab = "eco"
            self.modal_tab = "cards"
            self.control_groups = {1: [], 2: [], 3: [], 4: []}
            self.assign_group_mode = False
            self.show_metropolis_modal = False
            self.projectiles = []
            self.floating_texts = []
            self.minimap_alerts = []
            self.order_marker = None
            self.touch_down_pos = None
            self.touch_moved_far = False
            self.last_autosave_ts = time.monotonic()

            rng = random.Random(self.current_seed)
            self.init_terrain_tiles(rng)

            self._init_fog_grid()
            exp_loaded = data.get("explored")
            if isinstance(exp_loaded, list) and len(exp_loaded) == self.fog_rows and len(exp_loaded[0]) == self.fog_cols:
                self.explored = exp_loaded
                for r in range(self.fog_rows):
                    for c in range(self.fog_cols):
                        if self.explored[r][c]:
                            self.fog_darkness[r][c] = 0.42

            self.buildings = []
            for bd in data.get("buildings", []):
                btype = bd["btype"]
                if btype not in Building.STATS:
                    continue
                b = Building(btype, bd["x"], bd["y"], bd["owner"], bd["nation_name"], constructed=bd.get("constructed", True))
                b.hp = bd.get("hp", b.max_hp)
                b._last_alert_hp = b.hp
                b.build_progress = bd.get("build_progress", b.build_ticks_total)
                b.training_queue = bd.get("training_queue", [])
                rpos = bd.get("rally_pos")
                if isinstance(rpos, list) and len(rpos) == 2:
                    b.rally_pos = (float(rpos[0]), float(rpos[1]))
                self.buildings.append(b)

            self.units = []
            for ud in data.get("units", []):
                u = Unit(
                    ud["utype"], ud["x"], ud["y"], ud["owner"], ud["nation_name"],
                    self.age.get(ud["owner"], 0),
                    bonus_mods=self.get_nation_bonuses(ud["owner"]),
                )
                u.hp = ud.get("hp", u.max_hp)
                u._last_alert_hp = u.hp
                u.carry_type = ud.get("carry_type")
                u.carry_amount = ud.get("carry_amount", 0)
                u.ai_role = ud.get("ai_role")
                tpos = ud.get("target_pos")
                if isinstance(tpos, list) and len(tpos) == 2:
                    u.target_pos = (float(tpos[0]), float(tpos[1]))
                self.units.append(u)

            self.nodes = []
            for nd in data.get("nodes", []):
                n = ResourceNode(
                    nd["rtype"], nd["x"], nd["y"],
                    amount=nd.get("amount", 1000),
                    variant=nd.get("variant"),
                    is_animal=nd.get("is_animal", False),
                    rng=rng,
                    livestock_kind=nd.get("livestock_kind"),
                )
                n.max_amount = nd.get("max_amount", n.amount)
                n.hp = nd.get("hp", n.max_hp)
                n.dead = nd.get("dead", False)
                self.nodes.append(n)

            self.fog_dirty = True
            self._fog_surf = None
            self.update_fog()
            self.clamp_camera()
            self.state = "play"
            self.notify("Partida recuperada.")
            return True
        except Exception:
            return False

    def handle_resize(self, new_w, new_h):
        global SCREEN
        prev_view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        prev_cx = self.cam_x + (SCREEN_W / self.zoom) * 0.5
        prev_cy = self.cam_y + (prev_view_h / self.zoom) * 0.5

        SCREEN = pygame.display.set_mode((max(360, int(new_w)), max(320, int(new_h))), pygame.RESIZABLE)
        refresh_metrics()
        self.edge_pan_margin = 42 if IS_MOBILE else 30
        self.scaled_tile_cache.clear()
        self._mm_cached = None
        self._tint_surf = None
        self._fog_surf = None
        self._init_weather_particles()

        self.dragging_map = False
        self.selecting_box = False
        self.touch_down_pos = None
        self.touch_moved_far = False
        self.active_fingers.clear()
        self.pinch_prev_dist = None
        self.menu_scroll = max(0, min(650, self.menu_scroll))

        if self.state == "play":
            new_view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
            self.cam_x = prev_cx - (SCREEN_W / self.zoom) * 0.5
            self.cam_y = prev_cy - (new_view_h / self.zoom) * 0.5
            self.clamp_camera()
            self.mark_fog_dirty()

    def _record_unit_use(self, unit_name):
        usage = self.stats["unit_usage"]
        usage[unit_name] = usage.get(unit_name, 0) + 1

    def get_most_used_unit(self):
        usage = self.stats.get("unit_usage", {})
        if not usage:
            return "Ninguna"
        best_name, best_cnt = max(usage.items(), key=lambda kv: kv[1])
        return f"{best_name} ({best_cnt})"

    def are_allies(self, o1, o2):
        if o1 == o2:
            return True
        if o1 == "player" and o2.startswith("ai_"):
            idx = int(o2.split("_")[1])
            return idx < len(self.ai_configs) and self.ai_configs[idx]["stance"] == "ally"
        if o2 == "player" and o1.startswith("ai_"):
            idx = int(o1.split("_")[1])
            return idx < len(self.ai_configs) and self.ai_configs[idx]["stance"] == "ally"
        if o1.startswith("ai_") and o2.startswith("ai_"):
            i1 = int(o1.split("_")[1])
            i2 = int(o2.split("_")[1])
            s1 = self.ai_configs[i1]["stance"] if i1 < len(self.ai_configs) else "enemy"
            s2 = self.ai_configs[i2]["stance"] if i2 < len(self.ai_configs) else "enemy"
            return s1 == s2
        return False

    def are_enemies(self, o1, o2):
        return not self.are_allies(o1, o2)

    def is_water_x(self, x):
        if not self.has_river():
            return False
        return self.river_x0 <= x <= self.river_x1

    def is_on_bridge(self, x, y):
        if not self.has_river():
            return True
        for by in self.bridge_ys:
            r = get_fixed_bridge_world_rect(self.river_x0, self.river_x1, by)
            if r.left <= x <= r.right and r.top <= y <= r.bottom:
                return True
        for b in self.buildings:
            if b.hp > 0 and b.btype == "puente":
                half_h = 45.0
                left_x = min(self.river_x0, b.x) - 18.0
                right_x = max(self.river_x1, b.x) + 18.0
                if left_x <= x <= right_x and abs(y - b.y) <= half_h:
                    return True
        return False

    def get_crossing_points(self):
        if not self.has_river():
            return []
        mid_x = (self.river_x0 + self.river_x1) * 0.5
        pts = [(mid_x, float(by) + 55.0) for by in self.bridge_ys]
        for b in self.buildings:
            if b.hp > 0 and b.btype == "puente":
                pts.append((mid_x, b.y))
        return pts

    def plan_route_waypoints(self, sx, sy, tx, ty):
        if not self.has_river():
            return [(tx, ty)]
        same_side = (sx < self.river_x0 and tx < self.river_x0) or (sx > self.river_x1 and tx > self.river_x1)
        if same_side:
            return [(tx, ty)]
        crossings = self.get_crossing_points()
        if not crossings:
            return [(tx, ty)]
        best_cp = min(crossings, key=lambda cp: math.hypot(cp[0] - sx, cp[1] - sy) + math.hypot(tx - cp[0], ty - cp[1]))
        entry_x = self.river_x0 - 38.0 if sx < self.river_x0 else self.river_x1 + 38.0
        exit_x = self.river_x1 + 38.0 if sx < self.river_x0 else self.river_x0 - 38.0
        return [(entry_x, best_cp[1]), (exit_x, best_cp[1]), (tx, ty)]

    def init_terrain_tiles(self, rng):
        self.tile_size = 224
        self.ground_tiles = []
        self.water_tiles = []
        self.scaled_tile_cache.clear()
        biome_key = self.map_biome.lower()
        for i in range(4):
            for g_path in (
                get_asset_path("tiles", f"{biome_key}_grass_{i}.png"),
                get_asset_path("tiles", f"grass_{i}.png"),
            ):
                if os.path.exists(g_path):
                    try:
                        img = pygame.image.load(g_path).convert()
                        img = pygame.transform.scale(img, (self.tile_size, self.tile_size))
                        self.ground_tiles.append(img)
                        break
                    except Exception:
                        pass
            for w_path in (
                get_asset_path("tiles", f"{biome_key}_water_{i}.png"),
                get_asset_path("tiles", f"water_{i}.png"),
            ):
                if os.path.exists(w_path):
                    try:
                        w_img = pygame.image.load(w_path).convert()
                        w_img = pygame.transform.scale(w_img, (self.tile_size, self.tile_size))
                        self.water_tiles.append(w_img)
                        break
                    except Exception:
                        pass

        cols = math.ceil(MAP_W / self.tile_size) + 1
        rows = math.ceil(MAP_H / self.tile_size) + 1
        if self.ground_tiles:
            self.ground_grid = [[rng.randrange(len(self.ground_tiles)) for _ in range(cols)] for _ in range(rows)]
        else:
            self.ground_grid = None

        if self.water_tiles:
            self.water_grid = [[rng.randrange(len(self.water_tiles)) for _ in range(cols)] for _ in range(rows)]
        else:
            self.water_grid = None

    def get_scaled_tile(self, tile_list, tile_idx, scaled_tile, prefix):
        if scaled_tile == self.tile_size:
            return tile_list[tile_idx]
        key = (prefix, tile_idx, scaled_tile)
        cached = self.scaled_tile_cache.get(key)
        if cached is not None:
            return cached
        if len(self.scaled_tile_cache) > 48:
            self.scaled_tile_cache.clear()
        img = pygame.transform.scale(tile_list[tile_idx], (scaled_tile, scaled_tile))
        self.scaled_tile_cache[key] = img
        return img

    def set_zoom(self, new_zoom, anchor_screen=None, silent=False):
        clamped = max(self.min_zoom, min(self.max_zoom, round(new_zoom, 2)))
        if abs(clamped - self.zoom) < 0.005:
            return
        if anchor_screen is None:
            view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
            anchor_screen = (SCREEN_W * 0.5, view_h * 0.5)
        world_x = anchor_screen[0] / self.zoom + self.cam_x
        world_y = anchor_screen[1] / self.zoom + self.cam_y
        self.zoom = clamped
        self.cam_x = world_x - anchor_screen[0] / self.zoom
        self.cam_y = world_y - anchor_screen[1] / self.zoom
        clear_sprite_cache()
        self._fog_surf = None
        self.clamp_camera()
        self.mark_fog_dirty()
        if not silent:
            self.notify(f"Zoom: {int(self.zoom * 100)}%")

    def mark_fog_dirty(self):
        self.fog_dirty = True

    def add_projectile(self, x1, y1, x2, y2, life, kind="arrow"):
        if len(self.projectiles) >= MAX_PROJECTILES:
            self.projectiles.pop(0)
        self.projectiles.append([x1, y1, x2, y2, life, life, kind])

    def set_order_marker(self, wx, wy, col=CYAN):
        self.order_marker = [float(wx), float(wy), 22, col]

    def spawn_unit_safe(self, unit):
        side_count = sum(1 for u in self.units if u.owner == unit.owner and u.hp > 0)
        if side_count >= MAX_UNITS_PER_SIDE:
            if unit.owner == "player":
                self.notify(f"Máximo de {MAX_UNITS_PER_SIDE} unidades activas alcanzado.")
            return False
        self.units.append(unit)
        self.mark_fog_dirty()
        return True

    def snap_building_position(self, btype, wx, wy):
        if btype == "puente" and self.has_river():
            snapped_x = (self.river_x0 + self.river_x1) * 0.5
            return snapped_x, float(wy)
        return float(wx), float(wy)

    def can_place_building(self, btype, wx, wy):
        if wx < 70 or wx > MAP_W - 70 or wy < 70 or wy > MAP_H - 70:
            return False, "Fuera de los límites del mapa."
        if btype == "astillero" and not self.has_river():
            return False, "Este mapa no tiene río/agua para un Astillero."
        in_river = self.has_river() and ((self.river_x0 - 20) <= wx <= (self.river_x1 + 20))
        if btype == "puente":
            if not self.has_river() or not ((self.river_x0 - 45) <= wx <= (self.river_x1 + 45)):
                return False, "El Puente debe colocarse cruzando el río."
        elif btype == "astillero":
            if not ((self.river_x0 - 180) <= wx <= (self.river_x0 + 12)):
                return False, "El Astillero debe ir en la orilla del río."
        elif in_river:
            return False, "No puedes construir dentro del río (usa un Puente)."

        cand_size = Building.STATS[btype]["size"] * (1.25 if IS_MOBILE else 1.05)
        cand_half = cand_size * 0.5
        if btype == "puente" and self.has_river():
            span_w = max(cand_size, (self.river_x1 - self.river_x0) + 36)
            cand_rect = pygame.Rect(wx - span_w * 0.5, wy - 45.0, span_w, 90.0)
        else:
            cand_rect = pygame.Rect(wx - cand_half, wy - cand_half, cand_size, cand_size)

        for b in self.buildings:
            if b.hp <= 0:
                continue
            other_sz = b.get_draw_size(1.0)
            other_rect = pygame.Rect(b.x - other_sz * 0.5 - 8, b.y - other_sz * 0.5 - 8, other_sz + 16, other_sz + 16)
            if cand_rect.colliderect(other_rect):
                return False, f"Ya hay un edificio ({b.name}) en ese espacio."

        for n in self.nodes:
            if n.amount <= 0:
                continue
            min_sep = cand_half + n.radius + 10
            dx = wx - n.x
            dy = wy - n.y
            if dx * dx + dy * dy < min_sep * min_sep:
                return False, "Hay un recurso o animal bloqueando ese lugar."

        return True, ""

    def try_place_building_at(self, btype, wx, wy):
        req_age = Building.STATS[btype].get("min_age", 0)
        if self.age["player"] < req_age:
            self.notify(f"Requiere {AGES[req_age]} para construir este edificio.")
            self.build_mode = None
            return False
        cost = Building.STATS[btype]["cost"]
        if not self.can_afford("player", cost):
            self.notify("Recursos insuficientes para construir.")
            self.build_mode = None
            return False
        px, py = self.snap_building_position(btype, wx, wy)
        ok, reason = self.can_place_building(btype, px, py)
        if not ok:
            self.notify(reason)
            return False
        self.pay_cost("player", cost)
        new_b = Building(btype, px, py, "player", self.player_nation, constructed=False)
        self.buildings.append(new_b)
        self.mark_fog_dirty()
        sel_u, _ = self.get_selected()
        builders = [u for u in sel_u if u.utype == "aldeano"]
        if not builders:
            builders = [next((u for u in self.units if u.owner == "player" and u.utype == "aldeano"), None)]
        for b_u in builders:
            if b_u:
                b_u.target_building = new_b
                b_u.work_building = None
                b_u.target_node = None
                b_u.target_enemy = None
                b_u.target_pos = None
                b_u.waypoint_queue = []
        self.build_mode = None
        self.set_order_marker(px, py, GOLD_COL)
        play_sfx(SFX_CLICK)
        self.notify(f"Aldeano en camino a construir {Building.STATS[btype]['name']}...")
        return True

    def draw_build_ghost(self, z, view_h):
        if not self.build_mode or self.show_metropolis_modal or self.winner:
            return
        mx, my = self.pointer_pos
        if my <= TOP_BAR_H or my >= view_h:
            return
        btype = self.build_mode.split("_", 1)[1]
        wx, wy = mx / z + self.cam_x, my / z + self.cam_y
        px, py = self.snap_building_position(btype, wx, wy)
        ok_place, reason = self.can_place_building(btype, px, py)
        can_pay = self.can_afford("player", Building.STATS[btype]["cost"])
        valid = ok_place and can_pay
        col = GREEN if valid else RED

        sx = int((px - self.cam_x) * z)
        sy = int((py - self.cam_y) * z)
        sz = int(Building.STATS[btype]["size"] * (1.25 if IS_MOBILE else 1.05) * z)

        if btype == "puente" and self.has_river():
            bw = max(sz, int((self.river_x1 - self.river_x0 + 36) * z))
            bh = max(12, int(90 * z))
            rect = pygame.Rect(sx - bw // 2, sy - bh // 2, bw, bh)
        else:
            rect = pygame.Rect(sx - sz // 2, sy - sz // 2, sz, sz)

        pygame.draw.rect(SCREEN, col, rect, 2, border_radius=6)
        hint = reason if not ok_place else ("Faltan recursos" if not can_pay else f"Ubicar {Building.STATS[btype]['name']}")
        ht = get_cached_text(FONT_XS, hint, col)
        badge = pygame.Rect(sx - ht.get_width() // 2 - 6, rect.top - 22, ht.get_width() + 12, 18)
        pygame.draw.rect(SCREEN, DARK_UI, badge, border_radius=5)
        pygame.draw.rect(SCREEN, col, badge, 1, border_radius=5)
        SCREEN.blit(ht, (badge.x + 6, badge.y + 3))

    def _pick_spawn_point(self, rng, existing_pts, min_dist=1050, x_range=(260, MAP_W - 260), y_range=(260, MAP_H - 260)):
        lo_x, hi_x = min(x_range[0], x_range[1]), max(x_range[0], x_range[1])
        lo_y, hi_y = min(y_range[0], y_range[1]), max(y_range[0], y_range[1])
        for _ in range(60):
            px = rng.randint(lo_x, hi_x)
            py = rng.randint(lo_y, hi_y)
            if self.has_river() and (self.river_x0 - 170) <= px <= (self.river_x1 + 170):
                continue
            if all(math.hypot(px - ex, py - ey) >= min_dist for ex, ey in existing_pts):
                return px, py
        return rng.randint(lo_x, hi_x), rng.randint(lo_y, hi_y)

    def reset_match(self, use_new_seed=True):
        if use_new_seed or self.custom_seed is None:
            self.current_seed = random.randint(10000, 999999)
        else:
            self.current_seed = int(self.custom_seed)
        rng = random.Random(self.current_seed)

        b_cfg = MAP_BIOMES.get(self.map_biome, MAP_BIOMES["Continental"])
        d_cfg = DIFFICULTIES.get(self.difficulty, DIFFICULTIES["Normal"])
        layout_label = "Con Río" if self.map_layout == "con_rio" else "Sin Río"

        self.resources = {
            "player": {"alimentos": 450, "madera": 400, "piedra": 250, "oro": 250, "plata": 150, "carbon": 100},
        }
        self.age = {"player": 0}
        self.researched_techs = {"player": set()}
        ai_mult = d_cfg["ai_start_mult"]
        for i in range(self.ai_count):
            aid = f"ai_{i}"
            self.resources[aid] = {
                "alimentos": int(500 * ai_mult),
                "madera": int(450 * ai_mult),
                "piedra": int(300 * ai_mult),
                "oro": int(300 * ai_mult),
                "plata": int(150 * ai_mult),
                "carbon": int(100 * ai_mult),
            }
            self.age[aid] = 0
            self.researched_techs[aid] = set()

        self.stats = {
            "buildings_built": 0,
            "army_trained": 0,
            "unit_usage": {},
            "resources_gathered": {"alimentos": 0, "madera": 0, "piedra": 0, "oro": 0, "plata": 0, "carbon": 0},
        }

        self.xp = 140
        self.used_cards = set()
        self.show_metropolis_modal = False
        self.modal_tab = "cards"
        self.control_groups = {1: [], 2: [], 3: [], 4: []}
        self.assign_group_mode = False
        self.build_mode = None
        self.villager_tab = "eco"
        self.box_select_mode = False
        self.selecting_box = False
        self.box_start = (0, 0)
        self.box_end = (0, 0)
        self.order_marker = None
        self.touch_down_pos = None
        self.touch_moved_far = False
        self.edge_pan_margin = 42 if IS_MOBILE else 30
        self.active_fingers.clear()
        self.pinch_prev_dist = None
        self.last_tap_time = 0.0
        self.last_tap_utype = None
        self.minimap_alerts = []
        self.floating_texts = []
        self.last_autosave_ts = time.monotonic()
        self.time_of_day = 0.25
        self.weather_mode = rng.choice(self._allowed_weather_modes())
        self.weather_timer = 0
        self._init_weather_particles()
        self.status_msg = f"{self.map_biome} ({layout_label}) | {self.difficulty} | #{self.current_seed}"
        self.msg_timer = 240
        self.zoom = 1.0
        clear_sprite_cache()

        if self.map_layout == "sin_rio":
            self.river_x0 = -9999
            self.river_x1 = -9990
            self.bridge_ys = ()
            p_mx, p_my = self._pick_spawn_point(rng, [], min_dist=0, x_range=(280, MAP_W - 280), y_range=(280, MAP_H - 280))
        else:
            rw_min, rw_max = b_cfg["river_w"]
            self.river_x0 = rng.randint(1520, 2100)
            self.river_x1 = self.river_x0 + rng.randint(rw_min, rw_max)
            b1 = rng.randint(380, 1150)
            b2 = rng.randint(1620, 2420)
            self.bridge_ys = (b1, b2)
            p_mx = rng.randint(280, max(440, self.river_x0 - 340))
            p_my = rng.randint(300, MAP_H - 300)

        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        self.cam_x = float(p_mx - SCREEN_W * 0.5)
        self.cam_y = float(p_my - view_h * 0.5)
        self.dragging_map = False
        self.drag_start = (0, 0)
        self.cam_start = (0, 0)
        self.units = []
        self.buildings = []
        self.nodes = []
        self.projectiles = []
        self.ai_timer = 0
        self.frame_count = 0
        self.winner = None
        self.btn_restart = None
        self.minimap_rect = None
        self.quick_btns = []
        self.group_btns = []
        self.cam_btns = []
        self.zoom_btns = []
        self.action_btns = []
        self.card_btns = []
        self.tech_btns = []
        self.modal_tab_btns = []
        self.btn_close_modal = None

        self.init_terrain_tiles(rng)
        self._init_fog_grid()

        self.buildings.append(Building("metropoli", p_mx, p_my, "player", self.player_nation))
        self.buildings.append(Building("casa", p_mx - 95, p_my - 80, "player", self.player_nation))
        for i in range(4):
            self.units.append(Unit("aldeano", p_mx + 65 + i * 26, p_my - 40 + i * 24, "player", self.player_nation))
        self.units.append(Unit("milicia", p_mx + 95, p_my + 75, "player", self.player_nation))

        spawn_pts = [(p_mx, p_my)]
        used_nations = {self.player_nation}
        for i in range(self.ai_count):
            cfg = self.ai_configs[i]
            n_name = cfg["nation"]
            if n_name in used_nations:
                fallback = next((n for n in NATION_NAMES if n not in used_nations), n_name)
                cfg["nation"] = fallback
                n_name = fallback
            used_nations.add(n_name)
            aid = f"ai_{i}"
            stance = cfg["stance"]

            if self.map_layout == "sin_rio":
                a_mx, a_my = self._pick_spawn_point(rng, spawn_pts, min_dist=1050, x_range=(280, MAP_W - 280), y_range=(280, MAP_H - 280))
            else:
                if stance == "ally":
                    a_mx, a_my = self._pick_spawn_point(
                        rng, spawn_pts, min_dist=850,
                        x_range=(260, max(440, self.river_x0 - 300)),
                        y_range=(260, MAP_H - 260),
                    )
                else:
                    a_mx, a_my = self._pick_spawn_point(
                        rng, spawn_pts, min_dist=950,
                        x_range=(min(MAP_W - 440, self.river_x1 + 300), MAP_W - 260),
                        y_range=(260, MAP_H - 260),
                    )
            spawn_pts.append((a_mx, a_my))
            self.buildings.append(Building("metropoli", a_mx, a_my, aid, n_name))
            self.buildings.append(Building("casa", a_mx + (95 if a_mx < MAP_W * 0.5 else -95), a_my - 75, aid, n_name))
            for k in range(3):
                self.units.append(Unit("aldeano", a_mx - 65 + k * 24, a_my - 35 + k * 28, aid, n_name))
            self.units.append(Unit("milicia", a_mx - 85, a_my + 68, aid, n_name))

        def far_from_bases(x, y, margin=160):
            return all(math.hypot(x - bx, y - by) >= margin for bx, by in spawn_pts)

        rtypes = ["alimentos", "madera", "piedra", "oro", "plata", "carbon"]
        tree_variants = ["madera", "tree_0", "tree_1", "tree_2"]
        minerals = ["piedra", "oro", "plata", "carbon"]

        for bx, by in spawn_pts:
            for idx, rtype in enumerate(rtypes):
                ang = (idx / len(rtypes)) * math.tau + rng.uniform(-0.25, 0.25)
                dist = rng.randint(160, 260)
                rx = max(120, min(MAP_W - 120, bx + math.cos(ang) * dist))
                ry = max(120, min(MAP_H - 120, by + math.sin(ang) * dist))
                if self.has_river() and (self.river_x0 - 45) <= rx <= (self.river_x1 + 45):
                    rx = bx + (-1 if rx < bx else 1) * rng.randint(165, 240)
                variant = rng.choice(tree_variants) if rtype == "madera" else rtype
                self.nodes.append(ResourceNode(rtype, rx, ry, 1300, variant=variant, rng=rng))

        for _ in range(b_cfg["trees"]):
            for _ in range(10):
                tx = rng.randint(130, MAP_W - 130)
                ty = rng.randint(130, MAP_H - 130)
                if not (self.has_river() and (self.river_x0 - 35) <= tx <= (self.river_x1 + 35)) and far_from_bases(tx, ty, 150):
                    self.nodes.append(ResourceNode("madera", tx, ty, 1250, variant=rng.choice(tree_variants), rng=rng))
                    break

        for _ in range(b_cfg["animals"]):
            for _ in range(10):
                ax = rng.randint(150, MAP_W - 150)
                ay = rng.randint(150, MAP_H - 150)
                if not (self.has_river() and (self.river_x0 - 45) <= ax <= (self.river_x1 + 45)) and far_from_bases(ax, ay, 165):
                    self.nodes.append(ResourceNode("alimentos", ax, ay, 1000, variant="animal", is_animal=True, rng=rng))
                    break

        for m_i in range(b_cfg["minerals"]):
            mtype = minerals[m_i % len(minerals)]
            for _ in range(10):
                mx = rng.randint(140, MAP_W - 140)
                my = rng.randint(140, MAP_H - 140)
                if not (self.has_river() and (self.river_x0 - 45) <= mx <= (self.river_x1 + 45)) and far_from_bases(mx, my, 160):
                    self.nodes.append(ResourceNode(mtype, mx, my, 1350, variant=mtype, rng=rng))
                    break

        self.update_fog()
        for r in range(self.fog_rows):
            for c in range(self.fog_cols):
                if self.visible[r][c]:
                    self.fog_darkness[r][c] = 0.0
                elif self.explored[r][c]:
                    self.fog_darkness[r][c] = 0.42
        self._fog_surf = None
        self.clamp_camera()

    def clamp_camera(self):
        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        vis_w = SCREEN_W / self.zoom
        vis_h = view_h / self.zoom
        max_x = max(0.0, float(MAP_W) - vis_w)
        max_y = max(0.0, float(MAP_H) - vis_h)
        self.cam_x = max(0.0, min(max_x, float(self.cam_x)))
        self.cam_y = max(0.0, min(max_y, float(self.cam_y)))

    def center_on_base(self):
        metro = next((b for b in self.buildings if b.owner == "player" and b.btype == "metropoli"), None)
        if metro:
            view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
            self.cam_x = metro.x - (SCREEN_W / self.zoom) * 0.5
            self.cam_y = metro.y - (view_h / self.zoom) * 0.5
            self.clamp_camera()
            self.mark_fog_dirty()
            play_sfx(SFX_CLICK)
            self.notify("Cámara centrada en tu Metrópoli.")

    def select_idle_villager(self):
        idle = [u for u in self.units if u.owner == "player" and u.hp > 0 and u.is_idle_villager()]
        if not idle:
            self.notify("Todos tus aldeanos tienen tarea asignada.")
            return
        u0 = idle[0]
        self.clear_selection()
        u0.selected = True
        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        self.cam_x = u0.x - (SCREEN_W / self.zoom) * 0.5
        self.cam_y = u0.y - (view_h / self.zoom) * 0.5
        self.clamp_camera()
        self.mark_fog_dirty()
        play_sfx(SFX_CLICK)
        self.notify(f"Aldeano libre seleccionado ({len(idle)} sin tarea).")

    def get_pop_info(self, owner):
        cur_pop = sum(1 for u in self.units if u.owner == owner and u.hp > 0)
        queued_pop = sum(
            len(b.training_queue)
            for b in self.buildings
            if b.owner == owner and b.hp > 0
        )
        houses = sum(1 for b in self.buildings if b.owner == owner and b.btype == "casa" and b.hp > 0)
        metros = sum(1 for b in self.buildings if b.owner == owner and b.btype == "metropoli" and b.hp > 0)
        castles = sum(1 for b in self.buildings if b.owner == owner and b.btype == "castillo" and b.hp > 0)
        max_pop = min(MAX_UNITS_PER_SIDE, metros * 10 + houses * 8 + castles * 6)
        return cur_pop + queued_pop, max_pop

    def is_pos_visible(self, x, y):
        c = max(0, min(self.fog_cols - 1, int(x // FOG_CELL)))
        r = max(0, min(self.fog_rows - 1, int(y // FOG_CELL)))
        return self.visible[r][c]

    def is_pos_explored(self, x, y):
        c = max(0, min(self.fog_cols - 1, int(x // FOG_CELL)))
        r = max(0, min(self.fog_rows - 1, int(y // FOG_CELL)))
        return self.explored[r][c]

    def notify(self, text):
        self.status_msg = text
        self.msg_timer = 180

    def add_resource(self, owner, rtype, amount):
        self.resources[owner][rtype] = self.resources[owner].get(rtype, 0) + amount

    def can_afford(self, owner, cost):
        return all(self.resources[owner].get(k, 0) >= v for k, v in cost.items())

    def pay_cost(self, owner, cost):
        for k, v in cost.items():
            self.resources[owner][k] -= v

    def get_selected(self):
        sel_u = [u for u in self.units if u.selected]
        sel_b = [b for b in self.buildings if b.selected]
        return sel_u, sel_b

    def clear_selection(self):
        for u in self.units:
            u.selected = False
        for b in self.buildings:
            b.selected = False

    def select_all_army(self):
        self.clear_selection()
        count = 0
        for u in self.units:
            if u.owner == "player" and u.utype != "aldeano":
                u.selected = True
                count += 1
        play_sfx(SFX_CLICK)
        self.notify(f"Ejército seleccionado: {count} tropas." if count else "No tienes tropas militares aún.")

    def select_all_villagers(self):
        self.clear_selection()
        count = 0
        for u in self.units:
            if u.owner == "player" and u.utype == "aldeano":
                u.selected = True
                count += 1
        play_sfx(SFX_CLICK)
        self.notify(f"Aldeanos seleccionados: {count}.")

    def select_units_in_box(self, p1, p2):
        x1, x2 = sorted([p1[0] / self.zoom + self.cam_x, p2[0] / self.zoom + self.cam_x])
        y1, y2 = sorted([p1[1] / self.zoom + self.cam_y, p2[1] / self.zoom + self.cam_y])
        rect = pygame.Rect(x1, y1, max(4, x2 - x1), max(4, y2 - y1))
        self.clear_selection()
        army = [u for u in self.units if u.owner == "player" and u.utype != "aldeano" and rect.collidepoint((u.x, u.y))]
        vills = [u for u in self.units if u.owner == "player" and u.utype == "aldeano" and rect.collidepoint((u.x, u.y))]
        chosen = army if army else vills
        for u in chosen:
            u.selected = True
        play_sfx(SFX_CLICK)
        self.notify(f"Seleccionadas {len(chosen)} unidades." if chosen else "Ninguna unidad en el área.")

    def train_unit(self, utype, building):
        if not building.constructed:
            self.notify("Espera a que termine de construirse.")
            return
        if len(building.training_queue) >= 5:
            self.notify("Cola de entrenamiento llena (máx. 5).")
            return
        cur_p, max_p = self.get_pop_info("player")
        if cur_p >= max_p:
            self.notify("¡Límite de población! Construye más Casas.")
            return
        if utype == "unica":
            st = NATIONS[self.player_nation]["unique_unit"]
            cost = st["cost"]
            uname = st["name"]
            t_ticks = st.get("train_ticks", 170)
        else:
            st = Unit.BASE_STATS[utype]
            cost = st["cost"]
            uname = NATIONS[self.player_nation]["hero"] if utype == "heroe" else st["name"]
            t_ticks = st.get("train_ticks", 140)
        if not self.can_afford("player", cost):
            self.notify("Recursos insuficientes para entrenar.")
            return
        self.pay_cost("player", cost)
        building.queue_unit(utype, t_ticks, uname, cost=cost)
        play_sfx(SFX_CLICK)
        self.notify(f"En cola: {uname} ({t_ticks // 30}s).")

    def cancel_queued_unit(self, building):
        if not building.training_queue:
            return
        job = building.training_queue.pop()
        refund = job.get("cost", {})
        for k, v in refund.items():
            self.add_resource("player", k, v)
        play_sfx(SFX_CLICK)
        self.notify(f"Cancelado: {job.get('label', 'Unidad')} (recursos devueltos).")

    def finish_trained_unit(self, building, utype):
        owner = building.owner
        n_name = building.nation_name
        age_val = self.age.get(owner, 0)
        sx, sy = building.x + random.randint(-45, 45), building.y + 52
        if utype == "barco" and self.has_river():
            sx, sy = self.river_x0 + 45, building.y
        new_u = Unit(utype, sx, sy, owner, n_name, age_val, bonus_mods=self.get_nation_bonuses(owner))
        if self.spawn_unit_safe(new_u):
            if building.rally_pos and owner == "player":
                rx, ry = building.rally_pos
                if utype == "aldeano":
                    near_node = next(
                        (n for n in self.nodes if n.amount > 0 and math.hypot(n.x - rx, n.y - ry) <= 45),
                        None,
                    )
                    near_wb = next(
                        (b for b in self.buildings if b.constructed and b.hp > 0 and b.btype in Building.WORK_OUTPUTS and math.hypot(b.x - rx, b.y - ry) <= 55),
                        None,
                    )
                    if near_node:
                        new_u.target_node = near_node
                    elif near_wb:
                        new_u.work_building = near_wb
                    else:
                        new_u.waypoint_queue = self.plan_route_waypoints(new_u.x, new_u.y, rx, ry)
                        new_u.target_pos = new_u.waypoint_queue.pop(0)
                else:
                    new_u.waypoint_queue = self.plan_route_waypoints(new_u.x, new_u.y, rx, ry)
                    new_u.target_pos = new_u.waypoint_queue.pop(0)
            if owner == "player":
                self._record_unit_use(new_u.name)
                if utype != "aldeano":
                    self.stats["army_trained"] += 1
                play_sfx(SFX_CLICK)
                self.notify(f"¡{new_u.name} listo!")

    def advance_age(self):
        cur = self.age["player"]
        if cur >= 3:
            self.notify("Ya alcanzaste la Edad Imperial.")
            return
        cost = AGE_COSTS[cur + 1]
        if not self.can_afford("player", cost):
            self.notify("Faltan recursos para avanzar de Edad.")
            return
        self.pay_cost("player", cost)
        self.age["player"] += 1
        self.xp += 65
        self.apply_owner_upgrades_to_existing_units("player")
        play_sfx(SFX_AGE)
        self.notify(f"¡Avanzaste a {AGES[self.age['player']]}!")

    def claim_card(self, card):
        if card["id"] in self.used_cards:
            self.notify("Este envío ya fue reclamado.")
            return
        if self.xp < card["xp_cost"]:
            self.notify("XP insuficiente para este envío.")
            return
        self.xp -= card["xp_cost"]
        self.used_cards.add(card["id"])
        metro = next((b for b in self.buildings if b.owner == "player" and b.btype == "metropoli"), None)
        if "grant" in card:
            for k, v in card["grant"].items():
                self.add_resource("player", k, v)
        if "units" in card and metro:
            for i, ut in enumerate(card["units"]):
                u_obj = Unit(
                    ut, metro.x - 45 + i * 32, metro.y + 62,
                    "player", self.player_nation, self.age["player"],
                    bonus_mods=self.get_nation_bonuses("player"),
                )
                if self.spawn_unit_safe(u_obj):
                    self._record_unit_use(u_obj.name)
                    if ut != "aldeano":
                        self.stats["army_trained"] += 1
        play_sfx(SFX_AGE)
        self.notify(f"Envío recibido: {card['name']}")

    def _find_free_ai_spot(self, btype, bx, by):
        for _ in range(10):
            tx = bx + random.randint(-230, 230)
            ty = by + random.randint(-230, 230)
            ok, _ = self.can_place_building(btype, tx, ty)
            if ok:
                return tx, ty
        return None

    def update_ai(self):
        d_cfg = DIFFICULTIES.get(self.difficulty, DIFFICULTIES["Normal"])
        self.ai_timer += 1
        if self.ai_timer % d_cfg["ai_tick"] != 0:
            return

        for idx in range(self.ai_count):
            aid = f"ai_{idx}"
            cfg = self.ai_configs[idx]
            n_name = cfg["nation"]
            stance = cfg["stance"]

            metro = next((b for b in self.buildings if b.owner == aid and b.btype == "metropoli" and b.hp > 0), None)
            if not metro:
                continue

            ai_vills = [u for u in self.units if u.owner == aid and u.utype == "aldeano" and u.hp > 0]
            ai_mills = [b for b in self.buildings if b.owner == aid and b.btype == "molino" and b.constructed and b.hp > 0]
            ai_ranches = [b for b in self.buildings if b.owner == aid and b.btype == "ganaderia" and b.constructed and b.hp > 0]
            ai_cafes = [b for b in self.buildings if b.owner == aid and b.btype == "plantacion_cafe" and b.constructed and b.hp > 0]
            ai_mines = [b for b in self.buildings if b.owner == aid and b.btype == "mina_excavacion" and b.constructed and b.hp > 0]

            valid_nodes = [n for n in self.nodes if n.amount > 0]
            for v_i, u in enumerate(ai_vills):
                if u.carry_amount > 0 or (not u.target_node and not u.work_building and not u.target_pos):
                    if v_i % 5 == 0 and ai_ranches:
                        u.work_building = ai_ranches[0]
                        u.target_node = None
                    elif v_i % 5 == 1 and ai_mills:
                        u.work_building = ai_mills[0]
                        u.target_node = None
                    elif v_i % 5 == 2 and ai_cafes:
                        u.work_building = ai_cafes[0]
                        u.target_node = None
                    elif v_i % 5 == 3 and ai_mines:
                        u.work_building = ai_mines[0]
                        u.target_node = None
                    elif not u.target_node or u.target_node.amount <= 0:
                        if valid_nodes:
                            nearby = sorted(valid_nodes, key=lambda nd: (nd.x - metro.x) ** 2 + (nd.y - metro.y) ** 2)[:6]
                            u.target_node = nearby[(v_i + idx) % len(nearby)]
                            u.work_building = None

            cur_p, max_p = self.get_pop_info(aid)
            target_vills = 6 if self.difficulty in ("Difícil", "Experto") else 5

            if len(ai_vills) < target_vills and cur_p < max_p and not metro.training_queue and self.can_afford(aid, Unit.BASE_STATS["aldeano"]["cost"]):
                self.pay_cost(aid, Unit.BASE_STATS["aldeano"]["cost"])
                metro.queue_unit("aldeano", Unit.BASE_STATS["aldeano"]["train_ticks"], "Aldeano")
                continue

            if cur_p >= max_p - 2 and self.can_afford(aid, Building.STATS["casa"]["cost"]):
                spot = self._find_free_ai_spot("casa", metro.x, metro.y)
                if spot:
                    self.pay_cost(aid, Building.STATS["casa"]["cost"])
                    self.buildings.append(Building("casa", spot[0], spot[1], aid, n_name, constructed=True))
                    self.mark_fog_dirty()
                    continue

            ai_btypes = {b.btype for b in self.buildings if b.owner == aid}
            ai_age = self.age[aid]
            eco_order = ["almacen", "molino", "ganaderia", "mercado", "herreria", "hospital", "plantacion_cafe", "mina_excavacion"]
            mil_order = ["cuartel", "castillo", "torre", "establo", "fundicion"]
            built_one = False
            for btype in eco_order + mil_order:
                req_age = Building.STATS[btype].get("min_age", 0)
                if ai_age >= req_age and btype not in ai_btypes and self.can_afford(aid, Building.STATS[btype]["cost"]):
                    spot = self._find_free_ai_spot(btype, metro.x, metro.y)
                    if spot:
                        self.pay_cost(aid, Building.STATS[btype]["cost"])
                        nb = Building(btype, spot[0], spot[1], aid, n_name, constructed=True)
                        self.buildings.append(nb)
                        self.on_building_completed(nb)
                        self.mark_fog_dirty()
                        built_one = True
                        break
            if built_one:
                continue

            if self.age[aid] < 3:
                next_cost = AGE_COSTS[self.age[aid] + 1]
                if self.can_afford(aid, next_cost):
                    self.pay_cost(aid, next_cost)
                    self.age[aid] += 1
                    self.apply_owner_upgrades_to_existing_units(aid)
                    continue

            if cur_p < max_p:
                for b in self.buildings:
                    if b.owner == aid and b.constructed and not b.training_queue:
                        if b.btype == "castillo" and self.can_afford(aid, NATIONS[n_name]["unique_unit"]["cost"]):
                            self.pay_cost(aid, NATIONS[n_name]["unique_unit"]["cost"])
                            b.queue_unit("unica", NATIONS[n_name]["unique_unit"].get("train_ticks", 170), NATIONS[n_name]["unique_unit"]["name"])
                            break
                        elif b.btype == "fundicion" and self.can_afford(aid, Unit.BASE_STATS["artilleria"]["cost"]):
                            self.pay_cost(aid, Unit.BASE_STATS["artilleria"]["cost"])
                            b.queue_unit("artilleria", Unit.BASE_STATS["artilleria"]["train_ticks"], "Cañón")
                            break
                        elif b.btype == "establo" and self.can_afford(aid, Unit.BASE_STATS["caballeria"]["cost"]):
                            self.pay_cost(aid, Unit.BASE_STATS["caballeria"]["cost"])
                            b.queue_unit("caballeria", Unit.BASE_STATS["caballeria"]["train_ticks"], "Dragón")
                            break
                        elif b.btype == "cuartel" and self.can_afford(aid, Unit.BASE_STATS["fusilero"]["cost"]):
                            self.pay_cost(aid, Unit.BASE_STATS["fusilero"]["cost"])
                            b.queue_unit("fusilero", Unit.BASE_STATS["fusilero"]["train_ticks"], "Fusilero")
                            break

            ai_army = [u for u in self.units if u.owner == aid and u.utype != "aldeano" and u.hp > 0]
            def_quota = min(len(ai_army), d_cfg["ai_def_size"])
            defenders = ai_army[:def_quota]
            attackers = ai_army[def_quota:]

            for d_i, du in enumerate(defenders):
                du.ai_role = "guard"
                ang = (d_i / max(1, len(defenders))) * math.tau
                guard_x = metro.x + math.cos(ang) * 145.0
                guard_y = metro.y + math.sin(ang) * 145.0
                if not du.target_enemy and math.hypot(du.x - guard_x, du.y - guard_y) > 48.0:
                    du.waypoint_queue = self.plan_route_waypoints(du.x, du.y, guard_x, guard_y)
                    du.target_pos = du.waypoint_queue.pop(0)

            if stance != "ally":
                atk_group = d_cfg["ai_atk_size"]
                if len(attackers) >= atk_group and random.random() < d_cfg["ai_aggro"]:
                    enemy_targets = [
                        b for b in self.buildings
                        if self.are_enemies(aid, b.owner) and b.hp > 0
                    ]
                    enemy_targets.sort(key=lambda b: (0 if b.btype == "metropoli" else 1, (b.x - metro.x) ** 2 + (b.y - metro.y) ** 2))
                    if enemy_targets:
                        goal = enemy_targets[0]
                        attackers_sorted = sorted(attackers, key=lambda au: (0 if au.cat == "cav" else (1 if au.cat == "inf" else 2)))
                        for idx_a, u in enumerate(attackers_sorted):
                            u.ai_role = "flank" if u.cat == "cav" else ("siege" if u.cat == "art" else "vanguard")
                            if not u.target_enemy and not u.target_pos:
                                flank_y = (idx_a % 4 - 1.5) * 42 + (-65.0 if u.cat == "cav" else 0.0)
                                dest_x = max(80.0, min(MAP_W - 80.0, goal.x + ((idx_a % 4) - 1.5) * 36))
                                dest_y = max(80.0, min(MAP_H - 80.0, goal.y + flank_y))
                                u.waypoint_queue = self.plan_route_waypoints(u.x, u.y, dest_x, dest_y)
                                u.target_pos = u.waypoint_queue.pop(0)

    def update(self):
        if self.state != "play" or self.winner:
            return
        self.frame_count += 1
        self.update_edge_pan()
        self.update_weather_and_time()
        if self.msg_timer > 0:
            self.msg_timer -= 1
        if self.order_marker:
            self.order_marker[2] -= 1
            if self.order_marker[2] <= 0:
                self.order_marker = None
        if self.minimap_alerts:
            now_m = time.monotonic()
            self.minimap_alerts = [al for al in self.minimap_alerts if al[2] > now_m]
        if self.floating_texts:
            for ft in self.floating_texts:
                ft[1] -= 0.7
                ft[4] -= 1
            self.floating_texts = [ft for ft in self.floating_texts if ft[4] > 0]

        for n in self.nodes:
            if n.is_animal and n.amount > 0 and not n.dead:
                n.update(self)
        for idx, u in enumerate(self.units):
            u.update(self, idx)
        for b in self.buildings:
            b.update(self)
        if self.frame_count % 4 == 0 or self.fog_dirty:
            self.update_fog()
        if self.frame_count % 16 == 0:
            prev_u_len = len(self.units)
            prev_b_len = len(self.buildings)
            self.units = [u for u in self.units if u.hp > 0]
            self.buildings = [b for b in self.buildings if b.hp > 0]
            if len(self.units) != prev_u_len or len(self.buildings) != prev_b_len:
                self.mark_fog_dirty()
        for p in self.projectiles:
            p[4] -= 1
        if self.projectiles:
            self.projectiles = [p for p in self.projectiles if p[4] > 0]
        self.update_ai()

        if time.monotonic() - self.last_autosave_ts >= 150.0:
            self.save_game(silent=True)

        if self.frame_count % 30 == 0:
            p_metro = any(b.owner == "player" and b.btype == "metropoli" for b in self.buildings)
            any_enemy_metro = any(
                b.owner.startswith("ai_") and self.are_enemies("player", b.owner) and b.btype == "metropoli"
                for b in self.buildings
            )
            if not any_enemy_metro:
                self.winner = f"¡VICTORIA! {self.player_nation} (GMi) domina el mapa."
            elif not p_metro:
                self.winner = f"DERROTA. {self.player_nation} (GMi) perdió su Metrópoli."

    def draw_arrow_glyph(self, rect, direction):
        cx, cy = rect.centerx, rect.centery
        d = 7 if IS_MOBILE else 6
        if direction == "up":
            pts = [(cx, cy - d), (cx - d, cy + d - 1), (cx + d, cy + d - 1)]
        elif direction == "down":
            pts = [(cx, cy + d), (cx - d, cy - d + 1), (cx + d, cy - d + 1)]
        elif direction == "left":
            pts = [(cx - d, cy), (cx + d - 1, cy - d), (cx + d - 1, cy + d)]
        else:
            pts = [(cx + d, cy), (cx - d + 1, cy - d), (cx - d + 1, cy + d)]
        pygame.draw.polygon(SCREEN, WHITE, pts)

    def _draw_unit_stat_card(self, u0, count, card_rect):
        pygame.draw.rect(SCREEN, DARK_UI, card_rect, border_radius=6)
        pygame.draw.rect(SCREEN, GOLD_COL, card_rect, 1, border_radius=6)
        p_img = u0.get_portrait_sprite((36, 36), age_idx=self.age.get(u0.owner, 0))
        if p_img:
            SCREEN.blit(p_img, (card_rect.x + 6, card_rect.y + 8))
        else:
            pygame.draw.rect(SCREEN, RED if u0.owner != "player" else BLUE, (card_rect.x + 6, card_rect.y + 8, 36, 36), border_radius=4)

        title_lbl = f"{u0.name} ({count})" if count > 1 else u0.name
        SCREEN.set_clip(pygame.Rect(card_rect.x + 46, card_rect.y + 6, max(20, card_rect.width - 50), 16))
        SCREEN.blit(get_cached_text(FONT_XS, title_lbl, GOLD_COL), (card_rect.x + 46, card_rect.y + 8))
        SCREEN.set_clip(None)

        SCREEN.blit(get_cached_text(FONT_XS, f"HP: {u0.hp}/{u0.max_hp}", WHITE), (card_rect.x + 46, card_rect.y + 24))
        SCREEN.blit(get_cached_text(FONT_XS, f"ATK: {u0.atk}  VEL: {u0.speed:.1f}", SILVER_COL), (card_rect.x + 8, card_rect.y + 50))
        if u0.utype == "aldeano":
            res_lbl = u0.carry_type[:4].upper() if u0.carry_type else "NADA"
            carga_txt = f"Carga: {u0.carry_amount}/{u0.carry_cap} ({res_lbl})"
            carga_col = GREEN if u0.carry_amount > 0 else GRAY
        else:
            carga_txt = f"Alc: {int(u0.range)}  Cat: {u0.cat.upper()}"
            carga_col = CYAN
        SCREEN.set_clip(card_rect.inflate(-8, 0))
        SCREEN.blit(get_cached_text(FONT_XS, carga_txt, carga_col), (card_rect.x + 8, card_rect.y + 68))
        SCREEN.set_clip(None)

    # ==========================================
    # DIBUJO DE MENÚ Y JUEGO MÓVIL
    # ==========================================
    def draw_menu(self):
        SCREEN.fill(DARK_UI)
        title = FONT_LG.render("YSIMPERIAL", True, GOLD_COL)
        SCREEN.blit(title, (SCREEN_W // 2 - title.get_width() // 2, 6))

        cred = FONT_XS.render("Creador: Maikel Gil  |  GMi (Móvil)", True, CYAN)
        SCREEN.blit(cred, (SCREEN_W // 2 - cred.get_width() // 2, 28))

        biome_y = 44
        self.biome_btns = []
        bw_bio = (SCREEN_W - 40) // len(MAP_BIOME_NAMES)
        for i, bname in enumerate(MAP_BIOME_NAMES):
            br = pygame.Rect(20 + i * bw_bio, biome_y, bw_bio - 5, 22)
            active = (self.map_biome == bname)
            b_col = MAP_BIOMES[bname]["ground"]
            pygame.draw.rect(SCREEN, b_col if active else PANEL_BG, br, border_radius=6)
            pygame.draw.rect(SCREEN, GOLD_COL if active else BORDER_UI, br, 2 if active else 1, border_radius=6)
            bt = FONT_XS.render(bname, True, WHITE)
            SCREEN.blit(bt, (br.centerx - bt.get_width() // 2, br.centery - 6))
            self.biome_btns.append((br, bname))

        lay_y = 70
        self.layout_btns = []
        lw = (SCREEN_W - 40) // len(MAP_LAYOUTS)
        for i, (lkey, llabel) in enumerate(MAP_LAYOUTS):
            lr = pygame.Rect(20 + i * lw, lay_y, lw - 6, 22)
            active = (self.map_layout == lkey)
            pygame.draw.rect(SCREEN, BLUE if active else PANEL_BG, lr, border_radius=6)
            pygame.draw.rect(SCREEN, GOLD_COL if active else BORDER_UI, lr, 2 if active else 1, border_radius=6)
            lt = FONT_XS.render(llabel, True, WHITE)
            SCREEN.blit(lt, (lr.centerx - lt.get_width() // 2, lr.centery - 6))
            self.layout_btns.append((lr, lkey))

        diff_y = 96
        self.diff_btns = []
        dw_diff = (SCREEN_W - 40) // len(DIFFICULTY_NAMES)
        for i, dname in enumerate(DIFFICULTY_NAMES):
            dr = pygame.Rect(20 + i * dw_diff, diff_y, dw_diff - 5, 22)
            active = (self.difficulty == dname)
            pygame.draw.rect(SCREEN, CYAN if active else PANEL_BG, dr, border_radius=6)
            pygame.draw.rect(SCREEN, GOLD_COL if active else BORDER_UI, dr, 2 if active else 1, border_radius=6)
            dt = FONT_XS.render(dname, True, BLACK if active else WHITE)
            SCREEN.blit(dt, (dr.centerx - dt.get_width() // 2, dr.centery - 6))
            self.diff_btns.append((dr, dname))

        top_ctrl_y = 122
        seed_mode = "Fija" if self.custom_seed is not None else "Auto"
        seed_val = self.custom_seed if self.custom_seed is not None else self.current_seed
        seed_label = f"Semilla #{seed_val} ({seed_mode})"
        self.btn_new_seed = pygame.Rect(20, top_ctrl_y, 178 if IS_MOBILE else 220, 23)
        pygame.draw.rect(SCREEN, PANEL_BG, self.btn_new_seed, border_radius=6)
        pygame.draw.rect(SCREEN, GOLD_COL, self.btn_new_seed, 1, border_radius=6)
        stxt = FONT_XS.render(seed_label, True, GOLD_COL)
        SCREEN.set_clip(self.btn_new_seed.inflate(-6, 0))
        SCREEN.blit(stxt, (self.btn_new_seed.x + 8, self.btn_new_seed.y + 5))
        SCREEN.set_clip(None)

        ia_lbl = FONT_XS.render("IA:", True, WHITE)
        ia_lbl_x = self.btn_new_seed.right + 8
        SCREEN.blit(ia_lbl, (ia_lbl_x, top_ctrl_y + 5))
        self.ai_count_btns = []
        avail_w = max(80, SCREEN_W - (ia_lbl_x + 26) - 20)
        btn_n_w = max(16, avail_w // 8)
        for n_cnt in range(1, 9):
            nr = pygame.Rect(ia_lbl_x + 24 + (n_cnt - 1) * btn_n_w, top_ctrl_y, btn_n_w - 2, 23)
            active = (self.ai_count == n_cnt)
            pygame.draw.rect(SCREEN, GREEN if active else PANEL_BG, nr, border_radius=5)
            pygame.draw.rect(SCREEN, BORDER_UI, nr, 1, border_radius=5)
            nt = FONT_XS.render(str(n_cnt), True, BLACK if active else WHITE)
            SCREEN.blit(nt, (nr.centerx - nt.get_width() // 2, nr.centery - 6))
            self.ai_count_btns.append((nr, n_cnt))

        ai_bar_y = 149
        self.ai_slot_btns = []
        slot_cols = 4
        slot_w = (SCREEN_W - 40 - (slot_cols - 1) * 4) // slot_cols
        for i in range(self.ai_count):
            cfg = self.ai_configs[i]
            sc = i % slot_cols
            sr = i // slot_cols
            sx = 20 + sc * (slot_w + 4)
            sy = ai_bar_y + sr * 23
            srect = pygame.Rect(sx, sy, slot_w, 20)
            is_ally = cfg["stance"] == "ally"
            pygame.draw.rect(SCREEN, (22, 52, 42) if is_ally else (58, 26, 28), srect, border_radius=5)
            pygame.draw.rect(SCREEN, GREEN if is_ally else RED, srect, 1, border_radius=5)
            bando_tag = "ALI" if is_ally else "ENE"
            sl_txt = FONT_XS.render(f"IA{i+1}[{bando_tag}] {cfg['nation'][:8]}", True, GREEN if is_ally else WHITE)
            SCREEN.set_clip(srect.inflate(-4, 0))
            SCREEN.blit(sl_txt, (srect.x + 5, srect.y + 4))
            SCREEN.set_clip(None)
            self.ai_slot_btns.append((srect, i))

        ai_rows = ((self.ai_count - 1) // slot_cols) + 1 if self.ai_count > 0 else 1
        reg_y = ai_bar_y + ai_rows * 23 + 4

        regions = ["Todas", "Europa", "América", "Asia", "África"]
        self.region_btns = []
        rw = (SCREEN_W - 40) // len(regions)
        for i, reg in enumerate(regions):
            r = pygame.Rect(20 + i * rw, reg_y, rw - 6, 24)
            col = BLUE if self.selected_region == reg else PANEL_BG
            pygame.draw.rect(SCREEN, col, r, border_radius=7)
            pygame.draw.rect(SCREEN, BORDER_UI, r, 1, border_radius=7)
            txt = FONT_XS.render(reg, True, WHITE)
            SCREEN.blit(txt, (r.centerx - txt.get_width() // 2, r.centery - 6))
            self.region_btns.append((r, reg))

        filtered = [
            (name, data) for name, data in NATIONS.items()
            if self.selected_region == "Todas" or data["region"] == self.selected_region
        ]
        cols = 2 if IS_MOBILE else 3
        card_w = (SCREEN_W - 40 - (cols - 1) * 10) // cols
        card_h = 64
        list_top = reg_y + 29
        list_bottom = SCREEN_H - 114
        clip_rect = pygame.Rect(15, list_top, SCREEN_W - 30, max(40, list_bottom - list_top))
        SCREEN.set_clip(clip_rect)
        self.nation_cards = []
        for idx, (name, data) in enumerate(filtered):
            c = idx % cols
            r_idx = idx // cols
            cx = 20 + c * (card_w + 10)
            cy = list_top + r_idx * (card_h + 6) - self.menu_scroll
            rect = pygame.Rect(cx, cy, card_w, card_h)
            self.nation_cards.append((rect, name))
            is_sel = (self.player_nation == name)
            pygame.draw.rect(SCREEN, (45, 55, 72) if is_sel else PANEL_BG, rect, border_radius=9)
            pygame.draw.rect(SCREEN, GOLD_COL if is_sel else BORDER_UI, rect, 2 if is_sel else 1, border_radius=9)
            pygame.draw.rect(SCREEN, data["color"], (cx + 8, cy + 8, 12, 46), border_radius=4)
            pygame.draw.rect(SCREEN, data["secondary"], (cx + 14, cy + 8, 6, 46), border_radius=4)
            n_txt = FONT_SM.render(f"{name}", True, WHITE)
            u_txt = FONT_XS.render(f"Única: {data['unique_unit']['name']}", True, GOLD_COL)
            h_txt = FONT_XS.render(f"Líder: {data['hero']}", True, SILVER_COL)
            SCREEN.blit(n_txt, (cx + 26, cy + 5))
            SCREEN.blit(u_txt, (cx + 26, cy + 23))
            SCREEN.blit(h_txt, (cx + 26, cy + 40))
        SCREEN.set_clip(None)

        info_box = pygame.Rect(20, SCREEN_H - 108, SCREEN_W - 40, 44)
        pygame.draw.rect(SCREEN, PANEL_BG, info_box, border_radius=8)
        sel_data = NATIONS[self.player_nation]
        lay_txt = "Con Río" if self.map_layout == "con_rio" else "Sin Río"
        b1 = FONT_XS.render(f"{self.map_biome} ({lay_txt}) | {self.difficulty}: {DIFFICULTIES[self.difficulty]['desc']}", True, GREEN)
        b2 = FONT_XS.render(f"{self.player_nation}: {sel_data['bonus_desc']}", True, GOLD_COL)
        SCREEN.set_clip(info_box.inflate(-10, 0))
        SCREEN.blit(b1, (info_box.x + 10, info_box.y + 6))
        SCREEN.blit(b2, (info_box.x + 10, info_box.y + 24))
        SCREEN.set_clip(None)

        self.btn_load_save = None
        if self.has_saved_game():
            btn_w = (SCREEN_W - 50) // 2
            self.btn_start = pygame.Rect(20, SCREEN_H - 56, btn_w, 42)
            self.btn_load_save = pygame.Rect(30 + btn_w, SCREEN_H - 56, btn_w, 42)
            pygame.draw.rect(SCREEN, GREEN, self.btn_start, border_radius=10)
            st_txt = FONT_SM.render("NUEVA PARTIDA", True, BLACK)
            SCREEN.blit(st_txt, (self.btn_start.centerx - st_txt.get_width() // 2, self.btn_start.centery - 7))

            pygame.draw.rect(SCREEN, BLUE, self.btn_load_save, border_radius=10)
            ld_txt = FONT_SM.render("CARGAR GUARDADO", True, WHITE)
            SCREEN.blit(ld_txt, (self.btn_load_save.centerx - ld_txt.get_width() // 2, self.btn_load_save.centery - 7))
        else:
            self.btn_start = pygame.Rect(SCREEN_W // 2 - 135, SCREEN_H - 56, 270, 42)
            pygame.draw.rect(SCREEN, GREEN, self.btn_start, border_radius=10)
            st_txt = FONT_MD.render("NUEVA PARTIDA", True, BLACK)
            SCREEN.blit(st_txt, (self.btn_start.centerx - st_txt.get_width() // 2, self.btn_start.centery - 9))

    def draw_minimap(self):
        mm_w, mm_h = (114, 80) if IS_MOBILE else (130, 90)
        mm_x = SCREEN_W - mm_w - 8
        mm_y = TOP_BAR_H + 6
        self.minimap_rect = pygame.Rect(mm_x, mm_y, mm_w, mm_h)
        if self.frame_count % 16 != 1 and getattr(self, "_mm_cached", None) is not None and self._mm_cached.get_size() == (mm_w, mm_h):
            SCREEN.blit(self._mm_cached, (mm_x, mm_y))
            self._draw_minimap_overlays(mm_x, mm_y, mm_w, mm_h)
            return

        g_col, _, w_col, _, _ = self.get_biome_colors()
        mm_surf = pygame.Surface((mm_w, mm_h))
        mm_surf.fill(g_col)
        if self.has_river():
            rx = int((self.river_x0 / MAP_W) * mm_w)
            rw = max(4, int(((self.river_x1 - self.river_x0) / MAP_W) * mm_w))
            pygame.draw.rect(mm_surf, w_col, (rx, 0, rw, mm_h))

        cw = mm_w / self.fog_cols
        ch = mm_h / self.fog_rows
        for r in range(0, self.fog_rows, 2):
            for c in range(0, self.fog_cols, 2):
                if not self.explored[r][c]:
                    pygame.draw.rect(mm_surf, BLACK, (c * cw, r * ch, math.ceil(cw * 2), math.ceil(ch * 2)))

        for b in self.buildings:
            if self.are_allies("player", b.owner) or self.is_pos_visible(b.x, b.y):
                bx = int((b.x / MAP_W) * mm_w)
                by = int((b.y / MAP_H) * mm_h)
                col = GREEN if self.are_allies("player", b.owner) else RED
                pygame.draw.rect(mm_surf, col, (bx - 2, by - 2, 4, 4))

        for u in self.units:
            if self.are_allies("player", u.owner) or self.is_pos_visible(u.x, u.y):
                ux = int((u.x / MAP_W) * mm_w)
                uy = int((u.y / MAP_H) * mm_h)
                col = WHITE if self.are_allies("player", u.owner) else RED
                pygame.draw.rect(mm_surf, col, (ux, uy, 2, 2))

        self._mm_cached = mm_surf
        SCREEN.blit(mm_surf, (mm_x, mm_y))
        self._draw_minimap_overlays(mm_x, mm_y, mm_w, mm_h)

    def _draw_minimap_overlays(self, mm_x, mm_y, mm_w, mm_h):
        pulse_r = 5 + (self.frame_count % 10)
        for ax, ay, _ in self.minimap_alerts:
            mx_a = mm_x + int((ax / MAP_W) * mm_w)
            my_a = mm_y + int((ay / MAP_H) * mm_h)
            pygame.draw.circle(SCREEN, RED, (mx_a, my_a), pulse_r, 2)

        vx = mm_x + int((self.cam_x / MAP_W) * mm_w)
        vy = mm_y + int((self.cam_y / MAP_H) * mm_h)
        vw = min(mm_w, max(6, int(((SCREEN_W / self.zoom) / MAP_W) * mm_w)))
        vh = min(mm_h, max(6, int((((SCREEN_H - BOTTOM_BAR_H) / self.zoom) / MAP_H) * mm_h)))
        pygame.draw.rect(SCREEN, GOLD_COL, (vx, vy, vw, vh), 1)
        pygame.draw.rect(SCREEN, WHITE, self.minimap_rect, 2)

    def draw_play(self):
        self.clamp_camera()
        view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
        z = self.zoom
        scaled_tile = max(8, int(self.tile_size * z))
        phase_name, tint_strength, _ = self.get_day_phase_info()
        night_factor = min(1.0, tint_strength / 0.24)
        g_col, _, w_col, sh_col, _ = self.get_biome_colors()

        c0 = max(0, int(self.cam_x // self.tile_size))
        c1 = min(math.ceil(MAP_W / self.tile_size) + 1, int((self.cam_x + SCREEN_W / z) // self.tile_size) + 2)
        r0 = max(0, int(self.cam_y // self.tile_size))
        r1 = min(math.ceil(MAP_H / self.tile_size) + 1, int((self.cam_y + view_h / z) // self.tile_size) + 2)

        if self.ground_tiles and self.ground_grid:
            for r in range(r0, r1):
                row_g = self.ground_grid[r]
                py_s = int((r * self.tile_size - self.cam_y) * z)
                for c in range(c0, c1):
                    tile_img = self.get_scaled_tile(self.ground_tiles, row_g[c], scaled_tile, "grass")
                    SCREEN.blit(tile_img, (int((c * self.tile_size - self.cam_x) * z), py_s))
        else:
            SCREEN.fill(g_col)

        if self.has_river():
            river_screen_x = int((self.river_x0 - self.cam_x) * z)
            river_screen_w = max(1, int((self.river_x1 - self.river_x0) * z))
            shore_pad = max(2, int(14 * z))

            shore_rect = pygame.Rect(river_screen_x - shore_pad, int(-self.cam_y * z), river_screen_w + shore_pad * 2, int(MAP_H * z))
            pygame.draw.rect(SCREEN, sh_col, shore_rect)

            water_clip = pygame.Rect(river_screen_x, 0, river_screen_w, view_h).clip(pygame.Rect(0, 0, SCREEN_W, view_h))
            if water_clip.width > 0 and water_clip.height > 0:
                prev_clip = SCREEN.get_clip()
                SCREEN.set_clip(water_clip)
                if self.water_tiles and self.water_grid:
                    wc0 = max(0, int(self.river_x0 // self.tile_size))
                    wc1 = min(len(self.water_grid[0]), int(self.river_x1 // self.tile_size) + 2)
                    for r in range(r0, r1):
                        row_w = self.water_grid[r]
                        py_s = int((r * self.tile_size - self.cam_y) * z)
                        for c in range(wc0, wc1):
                            w_img = self.get_scaled_tile(self.water_tiles, row_w[c], scaled_tile, "water")
                            SCREEN.blit(w_img, (int((c * self.tile_size - self.cam_x) * z), py_s))
                else:
                    pygame.draw.rect(SCREEN, w_col, (river_screen_x, int(-self.cam_y * z), river_screen_w, int(MAP_H * z)))
                SCREEN.set_clip(prev_clip)

            for by in self.bridge_ys:
                w_rect = get_fixed_bridge_world_rect(self.river_x0, self.river_x1, by)
                draw_detailed_bridge(SCREEN, w_rect, self.cam_x, self.cam_y, zoom=z, night_factor=night_factor)

        if self.order_marker:
            mx_s = int((self.order_marker[0] - self.cam_x) * z)
            my_s = int((self.order_marker[1] - self.cam_y) * z)
            rad_m = max(6, int((24 - self.order_marker[2]) * z))
            pygame.draw.circle(SCREEN, self.order_marker[3], (mx_s, my_s), rad_m, 2)

        for n in self.nodes:
            if n.is_animal and not n.dead:
                if self.is_pos_visible(n.x, n.y):
                    n.draw(SCREEN, self.cam_x, self.cam_y, z)
            elif self.is_pos_explored(n.x, n.y):
                n.draw(SCREEN, self.cam_x, self.cam_y, z)

        for b in self.buildings:
            if self.are_allies("player", b.owner) or self.is_pos_explored(b.x, b.y):
                b.draw(SCREEN, self.cam_x, self.cam_y, z, night_factor=night_factor, game=self)

        self.draw_build_ghost(z, view_h)

        for u in self.units:
            if self.are_allies("player", u.owner) or self.is_pos_visible(u.x, u.y):
                u.draw(SCREEN, self.cam_x, self.cam_y, z, age_idx=self.age.get(u.owner, 0))

        for p in self.projectiles:
            total_life = max(1, p[5])
            prog = 1.0 - (p[4] / total_life)
            bx = (p[0] + (p[2] - p[0]) * prog - self.cam_x) * z
            by = (p[1] + (p[3] - p[1]) * prog - self.cam_y) * z
            pygame.draw.circle(SCREEN, GOLD_COL if p[6] == "cannon" else WHITE, (int(bx), int(by)), max(3, int(5 * z) if p[6] == "cannon" else max(2, int(3 * z))))

        for ft in self.floating_texts:
            fx = int((ft[0] - self.cam_x) * z)
            fy = int((ft[1] - self.cam_y) * z)
            if -40 <= fx <= SCREEN_W + 40 and -20 <= fy <= view_h + 20:
                fsurf = get_cached_text(FONT_XS, ft[2], ft[3])
                SCREEN.blit(fsurf, (fx - fsurf.get_width() // 2, fy))

        self.draw_fog_layer(view_h, z)
        self.draw_weather_and_lighting(view_h)

        if self.selecting_box:
            bx1, bx2 = sorted([self.box_start[0], self.box_end[0]])
            by1, by2 = sorted([self.box_start[1], self.box_end[1]])
            pygame.draw.rect(SCREEN, CYAN, pygame.Rect(bx1, by1, bx2 - bx1, by2 - by1), 2)

        pygame.draw.rect(SCREEN, DARK_UI, (0, 0, SCREEN_W, TOP_BAR_H))
        res = self.resources["player"]
        cur_p, max_p = self.get_pop_info("player")
        fps_now = int(CLOCK.get_fps())
        items = [
            ("A", res["alimentos"], FOOD_COL),
            ("M", res["madera"], WOOD_COL),
            ("P", res["piedra"], STONE_COL),
            ("O", res["oro"], GOLD_COL),
            ("Pl", res["plata"], SILVER_COL),
            ("C", res["carbon"], GRAY),
            ("Pob", f"{cur_p}/{max_p}", GREEN if cur_p < max_p else RED),
            ("FPS", fps_now if fps_now > 0 else "--", CYAN),
        ]
        step = max(1, SCREEN_W // len(items))
        for i, (lbl, val, col) in enumerate(items):
            t = get_cached_text(FONT_XS, f"{lbl}:{val}", col)
            SCREEN.blit(t, (6 + i * step, 8))
        w_lbl = WEATHER_LABELS.get(self.weather_mode, "Sol")
        lay_short = "Río" if self.has_river() else "Abierto"
        age_lbl = get_cached_text(
            FONT_XS,
            f"{self.player_nation} | {self.map_biome} ({lay_short}) | {self.difficulty} | {phase_name} | {w_lbl} | {AGES[self.age['player']]} | XP:{self.xp}",
            WHITE,
        )
        SCREEN.set_clip(pygame.Rect(6, 30, max(80, SCREEN_W - 140), 18))
        SCREEN.blit(age_lbl, (8, 30))
        SCREEN.set_clip(None)

        self.draw_minimap()
        if self.msg_timer > 0:
            m_surf = get_cached_text(FONT_XS, self.status_msg, GOLD_COL)
            max_msg_w = max(80, SCREEN_W - 140)
            msg_box_w = min(m_surf.get_width() + 14, max_msg_w)
            pygame.draw.rect(SCREEN, (15, 20, 28), (8, TOP_BAR_H + 6, msg_box_w, 22), border_radius=6)
            SCREEN.set_clip(pygame.Rect(12, TOP_BAR_H + 6, msg_box_w - 8, 22))
            SCREEN.blit(m_surf, (15, TOP_BAR_H + 10))
            SCREEN.set_clip(None)

        qb_h = 36 if IS_MOBILE else 32
        qb_gap = 6 if IS_MOBILE else 4
        qb_y2 = SCREEN_H - BOTTOM_BAR_H - qb_h - 6
        qb_y1 = qb_y2 - qb_h - qb_gap
        self.quick_btns = []
        quick_defs = [
            ("Ejército", "sel_army", RED, 8, qb_y1, 68 if IS_MOBILE else 64),
            ("Aldeanos", "sel_vill", GREEN, 80 if IS_MOBILE else 76, qb_y1, 68 if IS_MOBILE else 64),
            ("Libre", "idle_vill", CYAN, 152 if IS_MOBILE else 144, qb_y1, 50 if IS_MOBILE else 46),
            ("Alto", "stop_units", GOLD_COL, 206 if IS_MOBILE else 194, qb_y1, 46 if IS_MOBILE else 44),
            ("Caja Sel.", "toggle_box", CYAN if self.box_select_mode else BORDER_UI, 8, qb_y2, 72 if IS_MOBILE else 68),
            ("Avanzar", "attack_move", RED, 84 if IS_MOBILE else 80, qb_y2, 62 if IS_MOBILE else 58),
            ("Base", "go_base", GOLD_COL, 150 if IS_MOBILE else 142, qb_y2, 50 if IS_MOBILE else 46),
            ("Deselec.", "deselect", GRAY, 204 if IS_MOBILE else 192, qb_y2, 58 if IS_MOBILE else 56),
        ]
        for qlbl, qact, qcol, qx, qy, qw in quick_defs:
            qr = pygame.Rect(qx, qy, qw, qb_h)
            fill_col = (24, 65, 65) if (qact == "toggle_box" and self.box_select_mode) else DARK_UI
            pygame.draw.rect(SCREEN, fill_col, qr, border_radius=8)
            pygame.draw.rect(SCREEN, qcol, qr, 2, border_radius=8)
            qt = get_cached_text(FONT_XS, qlbl, WHITE)
            SCREEN.blit(qt, (qr.centerx - qt.get_width() // 2, qr.centery - 6))
            self.quick_btns.append((qr, qact))

        self.group_btns = []
        grp_h = 32 if IS_MOBILE else 28
        grp_y = qb_y1 - grp_h - 8
        grp_start_x = 8
        g_btn_w = 36 if IS_MOBILE else 32
        for g_i in range(1, 5):
            gr = pygame.Rect(grp_start_x + (g_i - 1) * (g_btn_w + 4), grp_y, g_btn_w, grp_h)
            has_u = len([u for u in self.control_groups.get(g_i, []) if u.hp > 0 and u in self.units]) > 0
            g_col = GOLD_COL if self.assign_group_mode else (GREEN if has_u else BORDER_UI)
            pygame.draw.rect(SCREEN, (45, 38, 18) if self.assign_group_mode else DARK_UI, gr, border_radius=6)
            pygame.draw.rect(SCREEN, g_col, gr, 2 if (self.assign_group_mode or has_u) else 1, border_radius=6)
            gt = get_cached_text(FONT_XS, f"G{g_i}", GOLD_COL if self.assign_group_mode else WHITE)
            SCREEN.blit(gt, (gr.centerx - gt.get_width() // 2, gr.centery - 6))
            self.group_btns.append((gr, "group", g_i))

        set_g_rect = pygame.Rect(grp_start_x + 4 * (g_btn_w + 4) + 2, grp_y, 64 if IS_MOBILE else 58, grp_h)
        pygame.draw.rect(SCREEN, GOLD_COL if self.assign_group_mode else PANEL_BG, set_g_rect, border_radius=6)
        pygame.draw.rect(SCREEN, GOLD_COL, set_g_rect, 1, border_radius=6)
        sgt = get_cached_text(FONT_XS, "Fijar G" if not self.assign_group_mode else "Listo", BLACK if self.assign_group_mode else GOLD_COL)
        SCREEN.blit(sgt, (set_g_rect.centerx - sgt.get_width() // 2, set_g_rect.centery - 6))
        self.group_btns.append((set_g_rect, "toggle_assign", 0))

        d_sz = 38 if IS_MOBILE else 32
        d_gap = 4 if IS_MOBILE else 1
        pad_w = d_sz * 3 + d_gap * 2
        pad_x = SCREEN_W - pad_w - 8
        pad_y = SCREEN_H - BOTTOM_BAR_H - (d_sz * 3 + d_gap * 2) - 8

        self.zoom_btns = []
        z_sz = 38 if IS_MOBILE else 34
        z_plus = pygame.Rect(pad_x - z_sz - 8 if not IS_MOBILE else SCREEN_W - z_sz - 10, pad_y + 14 if not IS_MOBILE else SCREEN_H - BOTTOM_BAR_H - z_sz * 2 - 18, z_sz, z_sz)
        z_minus = pygame.Rect(z_plus.x, z_plus.bottom + 8, z_sz, z_sz)
        for z_rect, z_lbl, z_delta in ((z_plus, "+", 0.14), (z_minus, "-", -0.14)):
            pygame.draw.rect(SCREEN, DARK_UI, z_rect, border_radius=8)
            pygame.draw.rect(SCREEN, GOLD_COL, z_rect, 2, border_radius=8)
            zt = get_cached_text(FONT_MD, z_lbl, WHITE)
            SCREEN.blit(zt, (z_rect.centerx - zt.get_width() // 2, z_rect.centery - zt.get_height() // 2))
            self.zoom_btns.append((z_rect, z_delta))

        self.cam_btns = []
        if not IS_MOBILE:
            dirs = [
                ("up", (pad_x + d_sz + d_gap, pad_y, d_sz, d_sz), (0, -240)),
                ("down", (pad_x + d_sz + d_gap, pad_y + (d_sz + d_gap) * 2, d_sz, d_sz), (0, 240)),
                ("left", (pad_x, pad_y + d_sz + d_gap, d_sz, d_sz), (-240, 0)),
                ("right", (pad_x + (d_sz + d_gap) * 2, pad_y + d_sz + d_gap, d_sz, d_sz), (240, 0)),
            ]
            for arrow_dir, rect_t, delta in dirs:
                r = pygame.Rect(rect_t)
                pygame.draw.rect(SCREEN, (30, 36, 46), r, border_radius=8)
                pygame.draw.rect(SCREEN, BORDER_UI, r, 1, border_radius=8)
                self.draw_arrow_glyph(r, arrow_dir)
                self.cam_btns.append((r, delta))

        panel_y = SCREEN_H - BOTTOM_BAR_H
        pygame.draw.rect(SCREEN, PANEL_BG, (0, panel_y, SCREEN_W, SCREEN_H - panel_y))
        pygame.draw.line(SCREEN, BORDER_UI, (0, panel_y), (SCREEN_W, panel_y), 2)
        self.action_btns = []
        sel_u, sel_b = self.get_selected()

        side_w = 104 if IS_MOBILE else 128
        side_x = SCREEN_W - side_w - 8

        btn_metro = pygame.Rect(side_x, panel_y + 10, side_w, 34 if IS_MOBILE else 32)
        pygame.draw.rect(SCREEN, BLUE, btn_metro, border_radius=8)
        mt = get_cached_text(FONT_XS, "Envíos/Tec" if IS_MOBILE else "Envíos y Árbol Tec", WHITE)
        SCREEN.blit(mt, (btn_metro.centerx - mt.get_width() // 2, btn_metro.centery - 6))
        self.action_btns.append((btn_metro, "toggle_metro"))

        btn_age = pygame.Rect(side_x, panel_y + 48, side_w, 34 if IS_MOBILE else 32)
        pygame.draw.rect(SCREEN, GOLD_COL if self.age["player"] < 3 else GRAY, btn_age, border_radius=8)
        ag_t = get_cached_text(FONT_XS, "Subir Edad" if self.age["player"] < 3 else "Edad Máx", BLACK)
        SCREEN.blit(ag_t, (btn_age.centerx - ag_t.get_width() // 2, btn_age.centery - 6))
        self.action_btns.append((btn_age, "advance_age"))

        btn_save = pygame.Rect(side_x, panel_y + 86, side_w, 30 if IS_MOBILE else 28)
        pygame.draw.rect(SCREEN, DARK_UI, btn_save, border_radius=7)
        pygame.draw.rect(SCREEN, GREEN, btn_save, 1, border_radius=7)
        sv_t = get_cached_text(FONT_XS, "Guardar", GREEN)
        SCREEN.blit(sv_t, (btn_save.centerx - sv_t.get_width() // 2, btn_save.centery - 6))
        self.action_btns.append((btn_save, "save_now"))

        left_w = max(120, side_x - 16)
        cur_age = self.age["player"]
        if sel_u:
            u0 = sel_u[0]
            if any(u.utype == "aldeano" for u in sel_u):
                hdr = get_cached_text(FONT_SM, f"Aldeanos ({len(sel_u)}) — {self.player_nation}", WHITE)
                SCREEN.blit(hdr, (10, panel_y + 6))

                card_w = 144 if not IS_MOBILE else 122
                work_w = max(120, left_w - card_w - 8)

                tab_eco = pygame.Rect(10, panel_y + 26, 62, 24)
                tab_mil = pygame.Rect(76, panel_y + 26, 62, 24)
                btn_auto_res = pygame.Rect(142, panel_y + 26, max(54, work_w - 136), 24)

                pygame.draw.rect(SCREEN, BLUE if self.villager_tab == "eco" else DARK_UI, tab_eco, border_radius=5)
                pygame.draw.rect(SCREEN, BLUE if self.villager_tab == "mil" else DARK_UI, tab_mil, border_radius=5)
                pygame.draw.rect(SCREEN, GREEN, btn_auto_res, border_radius=5)

                SCREEN.blit(get_cached_text(FONT_XS, "Básicos", WHITE), (tab_eco.x + 8, tab_eco.y + 6))
                SCREEN.blit(get_cached_text(FONT_XS, "Militar", WHITE), (tab_mil.x + 10, tab_mil.y + 6))
                SCREEN.blit(get_cached_text(FONT_XS, "Recolectar", BLACK), (btn_auto_res.x + 6, btn_auto_res.y + 6))

                self.action_btns.append((tab_eco, "vill_tab_eco"))
                self.action_btns.append((tab_mil, "vill_tab_mil"))
                self.action_btns.append((btn_auto_res, "vill_gather_near"))

                if self.build_mode:
                    btn_cancel_b = pygame.Rect(10 + work_w + 6, panel_y + 2, card_w, 20)
                    pygame.draw.rect(SCREEN, RED, btn_cancel_b, border_radius=5)
                    cb_t = get_cached_text(FONT_XS, "Cancelar Obra (X)", WHITE)
                    SCREEN.blit(cb_t, (btn_cancel_b.centerx - cb_t.get_width() // 2, btn_cancel_b.centery - 6))
                    self.action_btns.append((btn_cancel_b, "cancel_build"))

                eco_list = [
                    ("Almacén 75M", "build_almacen"),
                    ("Molino 80M", "build_molino"),
                    ("Ganad. [E2]", "build_ganaderia"),
                    ("Mercado [E2]", "build_mercado"),
                    ("Puente 90M", "build_puente"),
                    ("Café [E2]", "build_plantacion_cafe"),
                    ("Mina [E2]", "build_mina_excavacion"),
                    ("Casa 50M", "build_casa"),
                ]
                mil_list = [
                    ("Herrer. [E2]", "build_herreria"),
                    ("Hospit. [E2]", "build_hospital"),
                    ("Castil. [E2]", "build_castillo"),
                    ("Torre [E2]", "build_torre"),
                    ("Cuartel [E2]", "build_cuartel"),
                    ("Establo [E3]", "build_establo"),
                    ("Astill. [E3]", "build_astillero"),
                    ("Fundic. [E4]", "build_fundicion"),
                ]
                b_list = eco_list if self.villager_tab == "eco" else mil_list

                cols_b = 2 if IS_MOBILE else 4
                bw = (work_w - (cols_b - 1) * 4) // cols_b
                bh_b = 30 if IS_MOBILE else 28
                for idx, (label, act) in enumerate(b_list):
                    btype = act.split("_", 1)[1]
                    req_age = Building.STATS[btype].get("min_age", 0)
                    unlocked = cur_age >= req_age and (btype != "puente" or self.has_river())
                    bx = 10 + (idx % cols_b) * (bw + 4)
                    by = panel_y + 54 + (idx // cols_b) * (bh_b + 4)
                    if by + bh_b > SCREEN_H - 4:
                        break
                    r = pygame.Rect(bx, by, bw, bh_b)
                    if not unlocked:
                        fill_c, txt_c = (28, 30, 36), GRAY
                    elif self.build_mode == act:
                        fill_c, txt_c = GREEN, BLACK
                    else:
                        fill_c, txt_c = DARK_UI, WHITE
                    pygame.draw.rect(SCREEN, fill_c, r, border_radius=6)
                    pygame.draw.rect(SCREEN, BORDER_UI if unlocked else (55, 58, 66), r, 1, border_radius=6)
                    lt = get_cached_text(FONT_XS, label, txt_c)
                    SCREEN.set_clip(r.inflate(-4, 0))
                    SCREEN.blit(lt, (r.centerx - lt.get_width() // 2, r.centery - 6))
                    SCREEN.set_clip(None)
                    self.action_btns.append((r, act))

                card_rect = pygame.Rect(10 + work_w + 6, panel_y + 24, card_w, 96)
                self._draw_unit_stat_card(u0, len(sel_u), card_rect)
            else:
                hdr = get_cached_text(FONT_SM, f"Tropas ({len(sel_u)}) — {self.player_nation}", WHITE)
                SCREEN.blit(hdr, (10, panel_y + 8))
                tip = get_cached_text(FONT_XS, "Toca para mover/atacar; doble toque = tipo; desliza o borde = cámara.", SILVER_COL)
                SCREEN.set_clip(pygame.Rect(10, panel_y + 34, max(80, left_w - 150), 22))
                SCREEN.blit(tip, (10, panel_y + 38))
                SCREEN.set_clip(None)
                card_w = 148 if not IS_MOBILE else 126
                card_rect = pygame.Rect(10 + max(120, left_w - card_w - 6), panel_y + 16, card_w, 96)
                self._draw_unit_stat_card(u0, len(sel_u), card_rect)
        elif sel_b:
            b0 = sel_b[0]
            if not b0.constructed:
                estado_txt = f" [Construyendo {int((b0.build_progress / max(1, b0.build_ticks_total)) * 100)}%]"
            elif b0.training_queue:
                q0 = b0.training_queue[0]
                pct = int((q0["progress"] / max(1, q0["total"])) * 100)
                estado_txt = f" [Creando {q0['label']} {pct}% | Cola:{len(b0.training_queue)}]"
            else:
                estado_txt = ""
            hdr = get_cached_text(FONT_SM, f"Edificio: {b0.name}{estado_txt} (HP: {b0.hp}/{b0.max_hp})", WHITE)
            SCREEN.blit(hdr, (10, panel_y + 8))
            u_unique = NATIONS[self.player_nation]["unique_unit"]
            train_map = {
                "metropoli": [("Aldeano (50A)", "train_aldeano"), ("Miliciano (55A 25M)", "train_milicia")],
                "castillo": [(f"* {u_unique['name']}", "train_unica")],
                "cuartel": [("Fusilero (70A 40O)", "train_fusilero")],
                "establo": [("Dragón (85A 45O)", "train_caballeria")],
                "fundicion": [("Cañón (100M 80O 40C)", "train_artilleria")],
                "astillero": [("Fragata (150M 90O)", "train_barco")],
            }
            options = list(train_map.get(b0.btype, []))
            if b0.btype == "mercado":
                options = [
                    ("100 Mad -> 70 Oro", "trade_madera_oro"),
                    ("100 Alim -> 70 Oro", "trade_alimentos_oro"),
                    ("100 Pie -> 70 Oro", "trade_piedra_oro"),
                    ("100 Pla -> 70 Oro", "trade_plata_oro"),
                ]
            if b0.training_queue and b0.owner == "player":
                options.append(("Cancelar Cola", "cancel_queue"))
            if options:
                bw = (left_w - (len(options) - 1) * 6) // len(options)
                for idx, (label, act) in enumerate(options):
                    r = pygame.Rect(10 + idx * (bw + 6), panel_y + 38, bw, 50 if IS_MOBILE else 46)
                    is_cancel = (act == "cancel_queue")
                    pygame.draw.rect(SCREEN, (65, 28, 28) if is_cancel else DARK_UI, r, border_radius=8)
                    pygame.draw.rect(SCREEN, RED if is_cancel else (GOLD_COL if "*" in label else BORDER_UI), r, 1, border_radius=8)
                    lt = get_cached_text(FONT_XS, label, WHITE if is_cancel else (GOLD_COL if "*" in label else WHITE))
                    SCREEN.set_clip(r.inflate(-4, 0))
                    SCREEN.blit(lt, (r.centerx - lt.get_width() // 2, r.centery - 6))
                    SCREEN.set_clip(None)
                    self.action_btns.append((r, act))
            elif b0.btype in Building.WORK_OUTPUTS:
                tip = get_cached_text(FONT_XS, "Selecciona un aldeano y toca este edificio para trabajar (carga máx. 50).", SILVER_COL)
                SCREEN.blit(tip, (10, panel_y + 38))
            elif b0.btype == "herreria":
                SCREEN.blit(get_cached_text(FONT_XS, "Bonifica +15% ATK y +10% HP a tus tropas terrestres.", GREEN), (10, panel_y + 38))
            elif b0.btype == "hospital":
                SCREEN.blit(get_cached_text(FONT_XS, "Cura gradualmente unidades aliadas cercanas (+12 HP).", GREEN), (10, panel_y + 38))
            if b0.owner == "player" and b0.btype in ("metropoli", "castillo", "cuartel", "establo", "fundicion", "astillero"):
                rally_txt = "Punto reunión: toca el mapa" if not b0.rally_pos else f"Reunión ({int(b0.rally_pos[0])},{int(b0.rally_pos[1])}) — toca mapa para cambiar"
                SCREEN.blit(get_cached_text(FONT_XS, rally_txt, GOLD_COL), (10, panel_y + 96))
        else:
            tip = get_cached_text(FONT_XS, "Toca para seleccionar, desliza el dedo o mantén en el borde para mover cámara.", SILVER_COL)
            SCREEN.blit(tip, (10, panel_y + 20))

        self.card_btns = []
        self.tech_btns = []
        self.modal_tab_btns = []
        self.btn_close_modal = None
        if self.show_metropolis_modal:
            modal = pygame.Rect(20, TOP_BAR_H + 15, SCREEN_W - 40, SCREEN_H - TOP_BAR_H - BOTTOM_BAR_H - 30)
            pygame.draw.rect(SCREEN, DARK_UI, modal, border_radius=12)
            pygame.draw.rect(SCREEN, GOLD_COL, modal, 2, border_radius=12)
            mh = FONT_MD.render(f"{self.player_nation.upper()} (XP: {self.xp})", True, GOLD_COL)
            SCREEN.blit(mh, (modal.x + 14, modal.y + 10))

            tab_c = pygame.Rect(modal.x + 220 if not IS_MOBILE else modal.x + 14, modal.y + 36 if IS_MOBILE else modal.y + 10, 110, 26)
            tab_t = pygame.Rect(tab_c.right + 8, tab_c.y, 145, 26)
            pygame.draw.rect(SCREEN, BLUE if self.modal_tab == "cards" else PANEL_BG, tab_c, border_radius=6)
            pygame.draw.rect(SCREEN, GOLD_COL if self.modal_tab == "tech" else PANEL_BG, tab_t, border_radius=6)
            SCREEN.blit(FONT_XS.render("Envíos Metrópoli", True, WHITE), (tab_c.x + 10, tab_c.y + 7))
            SCREEN.blit(FONT_XS.render("Árbol Tecnológico", True, BLACK if self.modal_tab == "tech" else WHITE), (tab_t.x + 12, tab_t.y + 7))
            self.modal_tab_btns = [(tab_c, "cards"), (tab_t, "tech")]

            self.btn_close_modal = pygame.Rect(modal.right - 36, modal.y + 10, 26, 26)
            pygame.draw.rect(SCREEN, RED, self.btn_close_modal, border_radius=6)
            SCREEN.blit(FONT_SM.render("X", True, WHITE), (self.btn_close_modal.x + 8, self.btn_close_modal.y + 4))

            body_top = modal.y + (68 if IS_MOBILE else 44)
            if self.modal_tab == "cards":
                cols = 2
                cw = (modal.width - 36) // cols
                ch = max(44, (modal.height - (body_top - modal.y) - 24) // 3)
                for idx, card in enumerate(METROPOLIS_CARDS):
                    c = idx % cols
                    r = idx // cols
                    cr = pygame.Rect(modal.x + 12 + c * (cw + 12), body_top + r * (ch + 6), cw, ch)
                    used = card["id"] in self.used_cards
                    can_buy = (not used) and (self.xp >= card["xp_cost"])
                    pygame.draw.rect(SCREEN, (45, 52, 64) if used else PANEL_BG, cr, border_radius=8)
                    pygame.draw.rect(SCREEN, GRAY if used else (GREEN if can_buy else BORDER_UI), cr, 2 if can_buy else 1, border_radius=8)
                    title_c = "USADO" if used else f"{card['name']} ({card['xp_cost']} XP)"
                    SCREEN.set_clip(cr.inflate(-10, 0))
                    SCREEN.blit(FONT_XS.render(title_c, True, GRAY if used else GOLD_COL), (cr.x + 8, cr.y + 6))
                    SCREEN.blit(FONT_XS.render(card["desc"], True, WHITE), (cr.x + 8, cr.y + 22))
                    SCREEN.set_clip(None)
                    self.card_btns.append((cr, card))
            else:
                techs = get_nation_tech_tree(self.player_nation)
                done_set = self.researched_techs.setdefault("player", set())
                th = max(56, (modal.height - (body_top - modal.y) - 24) // len(techs))
                for idx, tech in enumerate(techs):
                    tr = pygame.Rect(modal.x + 14, body_top + idx * (th + 8), modal.width - 28, th)
                    is_done = tech["id"] in done_set
                    age_ok = self.age["player"] >= tech.get("req_age", 0)
                    can_res = (not is_done) and age_ok and (self.xp >= tech["xp_cost"])
                    pygame.draw.rect(SCREEN, (24, 58, 42) if is_done else PANEL_BG, tr, border_radius=8)
                    pygame.draw.rect(SCREEN, GREEN if is_done else (GOLD_COL if can_res else BORDER_UI), tr, 2 if (is_done or can_res) else 1, border_radius=8)
                    status_lbl = "INVESTIGADA" if is_done else (f"Req. Edad {tech.get('req_age', 0) + 1}" if not age_ok else f"{tech['xp_cost']} XP")
                    SCREEN.set_clip(tr.inflate(-12, 0))
                    SCREEN.blit(FONT_SM.render(f"{tech['name']}  [{status_lbl}]", True, GREEN if is_done else GOLD_COL), (tr.x + 10, tr.y + 8))
                    SCREEN.blit(FONT_XS.render(tech["desc"], True, WHITE), (tr.x + 10, tr.y + 28))
                    SCREEN.set_clip(None)
                    self.tech_btns.append((tr, tech))

        if self.winner:
            box = pygame.Rect(24, SCREEN_H // 2 - 125, SCREEN_W - 48, 250)
            pygame.draw.rect(SCREEN, DARK_UI, box, border_radius=12)
            pygame.draw.rect(SCREEN, GOLD_COL, box, 2, border_radius=12)
            wt = FONT_MD.render(self.winner, True, GOLD_COL)
            SCREEN.blit(wt, (box.centerx - wt.get_width() // 2, box.y + 14))

            res_g = self.stats.get("resources_gathered", {})
            s1 = FONT_XS.render(
                f"Edificios: {self.stats['buildings_built']} | Tropas entrenadas: {self.stats['army_trained']} | Más usada: {self.get_most_used_unit()}",
                True, WHITE,
            )
            s2 = FONT_XS.render(
                f"Recolectado — A:{res_g.get('alimentos',0)} M:{res_g.get('madera',0)} P:{res_g.get('piedra',0)} O:{res_g.get('oro',0)} Pl:{res_g.get('plata',0)} C:{res_g.get('carbon',0)}",
                True, SILVER_COL,
            )
            SCREEN.set_clip(box.inflate(-16, 0))
            SCREEN.blit(s1, (box.x + 14, box.y + 46))
            SCREEN.blit(s2, (box.x + 14, box.y + 66))
            SCREEN.set_clip(None)

            self.btn_restart = pygame.Rect(box.centerx - 120, box.bottom - 52, 240, 38)
            pygame.draw.rect(SCREEN, GREEN, self.btn_restart, border_radius=8)
            rt = FONT_SM.render("VOLVER AL MENÚ", True, BLACK)
            SCREEN.blit(rt, (self.btn_restart.centerx - rt.get_width() // 2, self.btn_restart.centery - 7))

    def draw(self):
        if self.state == "menu":
            self.draw_menu()
        else:
            self.draw_play()

    # ==========================================
    # ENTRADA TÁCTIL Y DE RATÓN / TECLADO
    # ==========================================
    def handle_menu_click(self, pos):
        if self.btn_new_seed and self.btn_new_seed.collidepoint(pos):
            if self.custom_seed is None:
                self.custom_seed = self.current_seed
                self.notify(f"Semilla fijada en #{self.custom_seed}")
            else:
                self.custom_seed = None
                self.reset_match(use_new_seed=True)
            return

        for rect, bname in self.biome_btns:
            if rect.collidepoint(pos):
                self.map_biome = bname
                self.reset_match(use_new_seed=False)
                return

        for rect, lkey in self.layout_btns:
            if rect.collidepoint(pos):
                self.map_layout = lkey
                self.reset_match(use_new_seed=False)
                return

        for rect, dname in self.diff_btns:
            if rect.collidepoint(pos):
                self.difficulty = dname
                self.reset_match(use_new_seed=False)
                return

        for rect, n_cnt in self.ai_count_btns:
            if rect.collidepoint(pos):
                self.ai_count = n_cnt
                self.reset_match(use_new_seed=False)
                return

        for rect, s_idx in self.ai_slot_btns:
            if rect.collidepoint(pos) and s_idx < len(self.ai_configs):
                cfg = self.ai_configs[s_idx]
                used = {self.player_nation} | {c["nation"] for j, c in enumerate(self.ai_configs) if j != s_idx}
                cur_pos = NATION_NAMES.index(cfg["nation"]) if cfg["nation"] in NATION_NAMES else 0
                for step in range(1, len(NATION_NAMES) + 1):
                    cand = NATION_NAMES[(cur_pos + step) % len(NATION_NAMES)]
                    if cand not in used:
                        cfg["nation"] = cand
                        break
                if s_idx == 0:
                    cfg["stance"] = "enemy"
                else:
                    cfg["stance"] = "ally" if cfg["stance"] == "enemy" else "enemy"
                self.reset_match(use_new_seed=False)
                return

        for rect, reg in self.region_btns:
            if rect.collidepoint(pos):
                self.selected_region = reg
                self.menu_scroll = 0
                return
        for rect, name in self.nation_cards:
            if rect.collidepoint(pos):
                if any(c["nation"] == name for c in self.ai_configs[:self.ai_count]):
                    for idx_c, c in enumerate(self.ai_configs[:self.ai_count]):
                        if c["nation"] == name:
                            used_set = {name} | {x["nation"] for j, x in enumerate(self.ai_configs[:self.ai_count]) if j != idx_c}
                            repl = next((n for n in NATION_NAMES if n not in used_set), None)
                            if repl:
                                c["nation"] = repl
                self.player_nation = name
                self.reset_match(use_new_seed=False)
                return
        if self.btn_load_save and self.btn_load_save.collidepoint(pos):
            if self.load_game():
                return
        if self.btn_start and self.btn_start.collidepoint(pos):
            self.reset_match(use_new_seed=False)
            self.state = "play"

    def handle_play_click(self, pos):
        if self.winner:
            if self.btn_restart and self.btn_restart.collidepoint(pos):
                self.state = "menu"
                self.menu_scroll = 0
            return

        if self.show_metropolis_modal:
            if self.btn_close_modal and self.btn_close_modal.collidepoint(pos):
                self.show_metropolis_modal = False
                return
            for rect, tab_id in self.modal_tab_btns:
                if rect.collidepoint(pos):
                    self.modal_tab = tab_id
                    return
            for rect, card in self.card_btns:
                if rect.collidepoint(pos):
                    self.claim_card(card)
                    return
            for rect, tech in self.tech_btns:
                if rect.collidepoint(pos):
                    self.research_tech(tech)
                    return
            return

        for rect, delta in self.zoom_btns:
            if rect.collidepoint(pos):
                self.set_zoom(self.zoom + delta)
                return

        for rect, delta in self.cam_btns:
            if rect.collidepoint(pos):
                self.cam_x += delta[0] / self.zoom
                self.cam_y += delta[1] / self.zoom
                self.clamp_camera()
                self.mark_fog_dirty()
                return

        if self.minimap_rect and self.minimap_rect.collidepoint(pos):
            rx = (pos[0] - self.minimap_rect.x) / self.minimap_rect.width
            ry = (pos[1] - self.minimap_rect.y) / self.minimap_rect.height
            view_h = max(120, SCREEN_H - BOTTOM_BAR_H)
            self.cam_x = rx * MAP_W - (SCREEN_W / self.zoom) * 0.5
            self.cam_y = ry * MAP_H - (view_h / self.zoom) * 0.5
            self.clamp_camera()
            self.mark_fog_dirty()
            return

        for rect, act in self.quick_btns:
            if rect.collidepoint(pos):
                if act == "sel_army":
                    self.select_all_army()
                elif act == "sel_vill":
                    self.select_all_villagers()
                elif act == "idle_vill":
                    self.select_idle_villager()
                elif act == "stop_units":
                    self.stop_selected_units()
                elif act == "toggle_box":
                    self.box_select_mode = not self.box_select_mode
                    self.notify("Modo Caja activado: arrastra para seleccionar." if self.box_select_mode else "Modo Caja desactivado.")
                elif act == "attack_move":
                    self.attack_advance_selected()
                elif act == "go_base":
                    self.center_on_base()
                elif act == "deselect":
                    self.clear_selection()
                    self.build_mode = None
                return

        for rect, kind, g_val in self.group_btns:
            if rect.collidepoint(pos):
                if kind == "toggle_assign":
                    self.assign_group_mode = not self.assign_group_mode
                    self.notify("Toca G1-G4 para guardar el grupo actual." if self.assign_group_mode else "Modo fijar grupo cancelado.")
                elif kind == "group":
                    if self.assign_group_mode:
                        self.assign_control_group(g_val)
                    else:
                        self.recall_control_group(g_val)
                return

        for rect, act in self.action_btns:
            if rect.collidepoint(pos):
                if act == "toggle_metro":
                    self.show_metropolis_modal = not self.show_metropolis_modal
                elif act == "advance_age":
                    self.advance_age()
                elif act == "save_now":
                    self.save_game(silent=False)
                elif act == "vill_tab_eco":
                    self.villager_tab = "eco"
                elif act == "vill_tab_mil":
                    self.villager_tab = "mil"
                elif act == "cancel_build":
                    self.build_mode = None
                    self.notify("Construcción cancelada.")
                elif act == "vill_gather_near":
                    sel_u, _ = self.get_selected()
                    vills = [u for u in sel_u if u.utype == "aldeano"]
                    if vills:
                        assigned = 0
                        for u in vills:
                            best_n = None
                            best_d2 = float("inf")
                            for n in self.nodes:
                                if n.amount > 0 and self.is_pos_explored(n.x, n.y):
                                    d2 = (n.x - u.x) ** 2 + (n.y - u.y) ** 2
                                    if d2 < best_d2:
                                        best_d2 = d2
                                        best_n = n
                            if best_n:
                                u.target_node = best_n
                                u.work_building = None
                                u.target_building = None
                                u.target_pos = None
                                u.waypoint_queue = []
                                assigned += 1
                        play_sfx(SFX_CLICK)
                        self.notify(f"{assigned} aldeano(s) asignado(s) a recurso cercano.")
                elif act.startswith("build_"):
                    btype = act.split("_", 1)[1]
                    req_age = Building.STATS[btype].get("min_age", 0)
                    if self.age["player"] < req_age:
                        self.notify(f"Requiere {AGES[req_age]}.")
                        return
                    if btype == "puente" and not self.has_river():
                        self.notify("Este mapa no tiene río.")
                        return
                    if not self.can_afford("player", Building.STATS[btype]["cost"]):
                        self.notify("Recursos insuficientes para este edificio.")
                        return
                    self.build_mode = None if self.build_mode == act else act
                    if self.build_mode:
                        self.notify("Toca en el mapa para colocar la obra.")
                elif act.startswith("train_"):
                    utype = act.split("_", 1)[1]
                    _, sel_b = self.get_selected()
                    if sel_b:
                        self.train_unit(utype, sel_b[0])
                elif act == "cancel_queue":
                    _, sel_b = self.get_selected()
                    if sel_b and sel_b[0].owner == "player":
                        self.cancel_queued_unit(sel_b[0])
                elif act.startswith("trade_"):
                    parts = act.split("_")
                    if len(parts) == 3:
                        self.market_exchange(parts[1], parts[2], 100)
                return

        if pos[1] > SCREEN_H - BOTTOM_BAR_H:
            return

        wx, wy = pos[0] / self.zoom + self.cam_x, pos[1] / self.zoom + self.cam_y

        if self.build_mode:
            btype = self.build_mode.split("_", 1)[1]
            self.try_place_building_at(btype, wx, wy)
            return

        sel_u, sel_b = self.get_selected()

        clicked_u = None
        for u in self.units:
            hit_r = max(24.0, u.get_draw_radius(1.0) + 12.0)
            if math.hypot(wx - u.x, wy - u.y) <= hit_r:
                if u.owner == "player" or self.is_pos_visible(u.x, u.y):
                    clicked_u = u
                    break

        clicked_b = None
        for b in self.buildings:
            b_half = b.get_draw_size(1.0) * 0.5 + 10.0
            if abs(wx - b.x) <= b_half and abs(wy - b.y) <= b_half:
                if self.are_allies("player", b.owner) or self.is_pos_explored(b.x, b.y):
                    clicked_b = b
                    break

        clicked_node = None
        for n in self.nodes:
            if n.amount > 0 and math.hypot(wx - n.x, wy - n.y) <= n.radius + 16:
                if (n.is_animal and not n.dead and self.is_pos_visible(n.x, n.y)) or self.is_pos_explored(n.x, n.y):
                    clicked_node = n
                    break

        if sel_u:
            if clicked_u and self.are_enemies("player", clicked_u.owner):
                for u in sel_u:
                    u.target_enemy = clicked_u
                    u.target_pos = None
                    u.waypoint_queue = []
                self.set_order_marker(clicked_u.x, clicked_u.y, RED)
                play_sfx(SFX_CLICK)
                self.notify(f"Atacando a {clicked_u.name}.")
                return
            if clicked_b and self.are_enemies("player", clicked_b.owner):
                for u in sel_u:
                    u.target_enemy = clicked_b
                    u.target_pos = None
                    u.waypoint_queue = []
                self.set_order_marker(clicked_b.x, clicked_b.y, RED)
                play_sfx(SFX_CLICK)
                self.notify(f"Atacando {clicked_b.name}.")
                return
            if any(u.utype == "aldeano" for u in sel_u):
                if clicked_b and clicked_b.owner == "player" and not clicked_b.constructed:
                    for u in sel_u:
                        if u.utype == "aldeano":
                            u.target_building = clicked_b
                            u.work_building = None
                            u.target_node = None
                            u.target_pos = None
                            u.waypoint_queue = []
                    self.set_order_marker(clicked_b.x, clicked_b.y, GOLD_COL)
                    play_sfx(SFX_CLICK)
                    self.notify(f"Construyendo {clicked_b.name}.")
                    return
                if clicked_b and clicked_b.owner == "player" and clicked_b.constructed and clicked_b.btype in Building.WORK_OUTPUTS:
                    for u in sel_u:
                        if u.utype == "aldeano":
                            u.work_building = clicked_b
                            u.target_node = None
                            u.target_building = None
                            u.target_pos = None
                            u.waypoint_queue = []
                    self.set_order_marker(clicked_b.x, clicked_b.y, GREEN)
                    play_sfx(SFX_CLICK)
                    self.notify(f"Trabajando en {clicked_b.name}.")
                    return
                if clicked_node:
                    for u in sel_u:
                        if u.utype == "aldeano":
                            u.target_node = clicked_node
                            u.work_building = None
                            u.target_building = None
                            u.target_pos = None
                            u.waypoint_queue = []
                    self.set_order_marker(clicked_node.x, clicked_node.y, GREEN)
                    play_sfx(SFX_CLICK)
                    self.notify("Recolectando recurso.")
                    return

            if clicked_u and clicked_u.owner == "player":
                now_t = time.monotonic()
                if (now_t - self.last_tap_time) <= 0.32 and self.last_tap_utype == clicked_u.utype:
                    self.clear_selection()
                    matched = 0
                    for cand in self.units:
                        if cand.owner == "player" and cand.hp > 0 and cand.utype == clicked_u.utype:
                            if math.hypot(cand.x - clicked_u.x, cand.y - clicked_u.y) <= 560.0:
                                cand.selected = True
                                matched += 1
                    self.last_tap_time = 0.0
                    self.last_tap_utype = None
                    play_sfx(SFX_CLICK)
                    self.notify(f"Seleccionados {matched} ({clicked_u.name}) cercanos.")
                    return
                self.last_tap_time = now_t
                self.last_tap_utype = clicked_u.utype

            for i, u in enumerate(sel_u):
                ox, oy = (i % 4 - 1.5) * 28, (i // 4 - 1.5) * 28
                px = max(40.0, min(MAP_W - 40.0, wx + ox))
                py = max(40.0, min(MAP_H - 40.0, wy + oy))
                u.waypoint_queue = self.plan_route_waypoints(u.x, u.y, px, py)
                u.target_pos = u.waypoint_queue.pop(0)
                u.target_enemy = None
                if u.utype == "aldeano":
                    u.target_node = None
                    u.work_building = None
                    u.target_building = None
            self.set_order_marker(wx, wy, CYAN)
            play_sfx(SFX_CLICK)
            self.notify("Orden de movimiento enviada.")
            return

        if sel_b and sel_b[0].owner == "player":
            b0 = sel_b[0]
            if b0.btype in ("metropoli", "castillo", "cuartel", "establo", "fundicion", "astillero"):
                b0.rally_pos = (max(40.0, min(MAP_W - 40.0, wx)), max(40.0, min(MAP_H - 40.0, wy)))
                self.set_order_marker(b0.rally_pos[0], b0.rally_pos[1], GOLD_COL)
                play_sfx(SFX_CLICK)
                self.notify(f"Punto de reunión fijado en ({int(b0.rally_pos[0])}, {int(b0.rally_pos[1])}).")
                return

        self.clear_selection()
        if clicked_u:
            clicked_u.selected = True
            play_sfx(SFX_CLICK)
            self.notify(f"Seleccionado: {clicked_u.name}")
        elif clicked_b:
            clicked_b.selected = True
            play_sfx(SFX_CLICK)
            self.notify(f"Edificio: {clicked_b.name}")

    def handle_event(self, event):
        if event.type == pygame.VIDEORESIZE:
            self.handle_resize(event.w, event.h)
            return

        if event.type in (pygame.FINGERDOWN, pygame.FINGERMOTION, pygame.FINGERUP):
            if event.type == pygame.FINGERDOWN:
                self.handle_finger_down(event)
            elif event.type == pygame.FINGERMOTION:
                self.handle_finger_motion(event)
            else:
                self.handle_finger_up(event)
            return

        if event.type == pygame.MOUSEMOTION:
            self.pointer_pos = event.pos
            if len(self.active_fingers) >= 2:
                return
            if self.state == "menu" and event.buttons[0]:
                dy = self.menu_scroll_start - event.pos[1]
                if abs(dy) > 6:
                    self.touch_moved_far = True
                self.menu_scroll = max(0, min(650, self.menu_scroll + dy))
                self.menu_scroll_start = event.pos[1]
            elif self.state == "play":
                if self.selecting_box:
                    self.box_end = event.pos
                elif self.dragging_map:
                    dx = event.pos[0] - self.drag_start[0]
                    dy = event.pos[1] - self.drag_start[1]
                    if math.hypot(dx, dy) > 10:
                        self.touch_moved_far = True
                    if self.touch_moved_far:
                        self.cam_x = self.cam_start[0] - dx / self.zoom
                        self.cam_y = self.cam_start[1] - dy / self.zoom
                        self.clamp_camera()
                        self.mark_fog_dirty()

        elif event.type == pygame.MOUSEWHEEL:
            if self.state == "menu":
                self.menu_scroll = max(0, min(650, self.menu_scroll - event.y * 36))
            elif self.state == "play":
                self.set_zoom(self.zoom + event.y * 0.08, anchor_screen=self.pointer_pos, silent=True)

        elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
            self.pointer_pos = event.pos
            self.touch_down_pos = event.pos
            self.touch_moved_far = False
            if self.state == "menu":
                self.menu_scroll_start = event.pos[1]
            elif self.state == "play":
                if self.winner or self.show_metropolis_modal:
                    self.handle_play_click(event.pos)
                    return

                if len(self.active_fingers) >= 2:
                    return

                on_ui = (
                    event.pos[1] > SCREEN_H - BOTTOM_BAR_H
                    or (self.minimap_rect and self.minimap_rect.collidepoint(event.pos))
                    or any(r.collidepoint(event.pos) for r, _ in self.quick_btns)
                    or any(r.collidepoint(event.pos) for r, _, _ in self.group_btns)
                    or any(r.collidepoint(event.pos) for r, _ in self.zoom_btns)
                    or any(r.collidepoint(event.pos) for r, _ in self.cam_btns)
                    or any(r.collidepoint(event.pos) for r, _ in self.action_btns)
                )
                if on_ui:
                    self.handle_play_click(event.pos)
                elif self.box_select_mode:
                    self.selecting_box = True
                    self.box_start = event.pos
                    self.box_end = event.pos
                else:
                    self.dragging_map = True
                    self.drag_start = event.pos
                    self.cam_start = (self.cam_x, self.cam_y)

        elif event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            self.pointer_pos = event.pos
            if self.state == "menu":
                if not self.touch_moved_far:
                    self.handle_menu_click(event.pos)
                self.touch_down_pos = None
                self.touch_moved_far = False
            elif self.state == "play":
                if self.selecting_box:
                    self.selecting_box = False
                    self.select_units_in_box(self.box_start, event.pos)
                elif self.dragging_map:
                    self.dragging_map = False
                    if not self.touch_moved_far and self.touch_down_pos is not None:
                        self.handle_play_click(event.pos)
                self.touch_down_pos = None
                self.touch_moved_far = False

        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_ESCAPE:
                if self.show_metropolis_modal:
                    self.show_metropolis_modal = False
                elif self.build_mode:
                    self.build_mode = None
                    self.notify("Construcción cancelada.")
                elif self.state == "play":
                    self.save_game(silent=True)
                    self.state = "menu"
                    self.menu_scroll = 0
            elif self.state == "play" and not self.winner:
                step = 150 / self.zoom
                if event.key in (pygame.K_LEFT, pygame.K_a):
                    self.cam_x -= step
                elif event.key in (pygame.K_RIGHT, pygame.K_d):
                    self.cam_x += step
                elif event.key in (pygame.K_UP, pygame.K_w):
                    self.cam_y -= step
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    self.cam_y += step
                elif event.key in (pygame.K_PLUS, pygame.K_EQUALS, pygame.K_KP_PLUS):
                    self.set_zoom(self.zoom + 0.14)
                elif event.key in (pygame.K_MINUS, pygame.K_KP_MINUS):
                    self.set_zoom(self.zoom - 0.14)
                elif event.key == pygame.K_1:
                    self.recall_control_group(1)
                elif event.key == pygame.K_2:
                    self.recall_control_group(2)
                elif event.key == pygame.K_3:
                    self.recall_control_group(3)
                elif event.key == pygame.K_4:
                    self.recall_control_group(4)
                elif event.key == pygame.K_h:
                    self.center_on_base()
                elif event.key == pygame.K_PERIOD:
                    self.select_idle_villager()
                self.clamp_camera()
                self.mark_fog_dirty()


def main():
    game = Game()
    running = True
    while running:
        for event in pygame.event.get():
            if event.type == pygame.QUIT:
                if game.state == "play" and not game.winner:
                    game.save_game(silent=True)
                running = False
                break
            game.handle_event(event)
        if not running:
            break
        game.update()
        game.draw()
        pygame.display.flip()
        CLOCK.tick(30)
    pygame.quit()
    sys.exit()


if __name__ == "__main__":
    main()
