"""
Скрипт запуска приложения
"""
import os
import sys

# Создаем директорию для данных если её нет
os.makedirs('data', exist_ok=True)

# Исправляем проблему с отсутствующим dash_leaflet.dev.js
try:
    from fix_dash_leaflet import fix_dash_leaflet
    fix_dash_leaflet()
except Exception as e:
    print(f"Предупреждение: {e}")

if __name__ == '__main__':
    from app import app
    
    print("=" * 50)
    print("Система управления врачебными участками")
    print("=" * 50)
    print("\nПриложение запускается...")
    print("Откройте в браузере: http://localhost:8050")
    print("\nДля остановки нажмите Ctrl+C")
    print("=" * 50)
    
    # Dash 3.x: используем app.run в режиме разработки
    app.run(
        debug=True,
        dev_tools_hot_reload=True,  # Автоперезагрузка при изменении кода
        dev_tools_ui=True,  # UI для отладки
        dev_tools_props_check=True,  # Проверка пропсов
        port=8050,
        host='0.0.0.0'
    )

