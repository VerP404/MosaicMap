"""
Скрипт для исправления проблемы с отсутствующим dash_leaflet.dev.js
Создает копию min.js файла как dev.js если его нет
"""
import os
import shutil
from pathlib import Path

def fix_dash_leaflet():
    """Гарантирует наличие dash_leaflet.min.js и dash_leaflet.dev.js, копируя из dash_leaflet.js при необходимости."""
    try:
        import dash_leaflet
        leaflet_dir = Path(dash_leaflet.__file__).parent

        base_js = leaflet_dir / "dash_leaflet.js"
        min_js = leaflet_dir / "dash_leaflet.min.js"
        dev_js = leaflet_dir / "dash_leaflet.dev.js"

        if not base_js.exists():
            print(f"⚠ Файл dash_leaflet.js не найден в {leaflet_dir}")
            return False

        # Если нет min.js — копируем из base
        if not min_js.exists():
            try:
                shutil.copy2(base_js, min_js)
                print(f"✓ Создан файл: {min_js}")
            except Exception as e:
                print(f"⚠ Не удалось создать dash_leaflet.min.js: {e}")

        # Если нет dev.js — копируем из min (если появился) или base
        if not dev_js.exists():
            try:
                shutil.copy2(min_js if min_js.exists() else base_js, dev_js)
                print(f"✓ Создан файл: {dev_js}")
            except Exception as e:
                print(f"⚠ Не удалось создать dash_leaflet.dev.js: {e}")

        return True
    except Exception as e:
        print(f"⚠ Предупреждение: Не удалось исправить dash_leaflet: {e}")
        return False

if __name__ == '__main__':
    fix_dash_leaflet()

