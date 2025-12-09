"""
Конфигурация приложения
"""
import os

# База данных
DATABASE_PATH = os.path.join(os.path.dirname(__file__), 'data', 'medical_districts.db')

# OSM API endpoints
NOMINATIM_URL = "https://nominatim.openstreetmap.org"
# Несколько зеркал Overpass; используем по очереди при ошибках
OVERPASS_URLS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://overpass-api.de/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
]

# Лимиты для OSM API (1 запрос в секунду для Nominatim)
NOMINATIM_DELAY = 1.0  # секунды между запросами

# Настройки карты
DEFAULT_MAP_CENTER = [51.6720, 39.1843]  # Воронеж (можно изменить)
DEFAULT_ZOOM = 12

# Цвета участков по умолчанию
DEFAULT_DISTRICT_COLORS = [
    '#FF5733', '#33FF57', '#3357FF', '#FF33F5', '#F5FF33',
    '#33FFF5', '#FF8C33', '#8C33FF', '#33FF8C', '#FF338C'
]

