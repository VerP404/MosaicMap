"""
Планировщик для еженедельного сканирования новых адресов
"""
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger
from datetime import datetime
import atexit
import json

from database import Database
from osm_utils import query_buildings_in_polygon

scheduler = BackgroundScheduler()
db = Database()


def get_current_week_number():
    """Получить номер текущей недели"""
    return datetime.now().isocalendar()[1]


def weekly_address_scan():
    """Еженедельное сканирование новых адресов"""
    print(f"[{datetime.now()}] Запуск еженедельного сканирования...")
    
    try:
        # Получаем территорию обслуживания
        territory = db.get_service_territory()
        
        if not territory:
            print("Территория обслуживания не настроена. Пропускаем сканирование.")
            return
        
        polygon_geojson = json.loads(territory['polygon_geojson'])
        
        # Запрашиваем все здания в полигоне
        print("Запрос зданий из Overpass API...")
        all_addresses_osm = query_buildings_in_polygon(polygon_geojson)
        print(f"Найдено {len(all_addresses_osm)} зданий в OSM")
        
        # Получаем существующие OSM ID из БД
        existing_addresses = db.get_all_addresses()
        existing_osm_ids = set(
            str(addr['osm_id']) for addr in existing_addresses 
            if addr.get('osm_id')
        )
        
        # Находим новые адреса
        new_count = 0
        week_number = get_current_week_number()
        
        for addr in all_addresses_osm:
            osm_id = str(addr['osm_id'])
            
            if osm_id not in existing_osm_ids:
                # Проверяем, нет ли уже такого адреса (по координатам или названию)
                # Создаем новый адрес
                try:
                    address_id = db.create_address(
                        address=addr['address'],
                        latitude=addr['lat'],
                        longitude=addr['lon'],
                        osm_id=osm_id,
                        source='weekly_scan'
                    )
                    
                    # Логируем как новый
                    import sqlite3
                    conn = db.get_connection()
                    cursor = conn.cursor()
                    cursor.execute('''
                        INSERT INTO address_change_log 
                        (address_id, action, old_district_id, new_district_id, week_number)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (address_id, 'new', None, None, week_number))
                    conn.commit()
                    conn.close()
                    
                    new_count += 1
                except Exception as e:
                    print(f"Ошибка при создании адреса {addr['address']}: {e}")
                    continue
        
        print(f"Добавлено {new_count} новых адресов за неделю {week_number}")
    
    except Exception as e:
        print(f"Ошибка при еженедельном сканировании: {e}")


def start_scheduler():
    """Запустить планировщик"""
    # Запуск каждую неделю в понедельник в 00:00
    scheduler.add_job(
        weekly_address_scan,
        trigger=CronTrigger(day_of_week=0, hour=0, minute=0),  # Понедельник = 0
        id='weekly_address_scan',
        name='Еженедельное сканирование адресов',
        replace_existing=True
    )
    
    scheduler.start()
    print("Планировщик запущен. Сканирование будет выполняться каждый понедельник в 00:00")
    
    # Остановка при выходе
    atexit.register(lambda: scheduler.shutdown())


def manual_scan():
    """Ручной запуск сканирования (для тестирования)"""
    weekly_address_scan()


if __name__ == '__main__':
    # Тестовый запуск
    print("Ручной запуск сканирования...")
    manual_scan()

