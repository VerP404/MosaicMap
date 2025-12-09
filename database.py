"""
Модели базы данных и инициализация SQLite
"""
import sqlite3
import json
from datetime import datetime
from typing import Optional, List, Dict, Tuple
import os
from config import DATABASE_PATH

# Создаем директорию для БД если её нет
os.makedirs(os.path.dirname(DATABASE_PATH), exist_ok=True)


def init_database():
    """Инициализация базы данных со схемой"""
    conn = sqlite3.connect(DATABASE_PATH)
    cursor = conn.cursor()
    
    # Таблица корпусов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS corpus (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            address TEXT,
            polygon_geojson TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица врачебных участков
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS medical_district (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            description TEXT,
            color TEXT NOT NULL,
            corpus_id INTEGER NOT NULL,
            polygon_geojson TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY(corpus_id) REFERENCES corpus(id)
        )
    ''')
    
    # Таблица адресов
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS address (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            address TEXT NOT NULL,
            latitude REAL NOT NULL,
            longitude REAL NOT NULL,
            osm_id TEXT UNIQUE,
            source TEXT,
            polygon_geojson TEXT,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Таблица распределения адресов по участкам
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS address_assignment (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            address_id INTEGER NOT NULL UNIQUE,
            district_id INTEGER NOT NULL,
            assignment_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            is_active BOOLEAN DEFAULT 1,
            source TEXT,
            FOREIGN KEY(address_id) REFERENCES address(id),
            FOREIGN KEY(district_id) REFERENCES medical_district(id)
        )
    ''')
    
    # Таблица логов изменений
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS address_change_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            address_id INTEGER NOT NULL,
            action TEXT,
            old_district_id INTEGER,
            new_district_id INTEGER,
            change_date TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            week_number INTEGER,
            marked_as_reviewed BOOLEAN DEFAULT 0,
            FOREIGN KEY(address_id) REFERENCES address(id),
            FOREIGN KEY(old_district_id) REFERENCES medical_district(id),
            FOREIGN KEY(new_district_id) REFERENCES medical_district(id)
        )
    ''')
    
    # Таблица территории обслуживания
    cursor.execute('''
        CREATE TABLE IF NOT EXISTS service_territory (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            org_name TEXT,
            polygon_geojson TEXT NOT NULL,
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
            updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        )
    ''')
    
    # Миграция: добавление поля org_name если его нет
    try:
        cursor.execute('ALTER TABLE service_territory ADD COLUMN org_name TEXT')
    except sqlite3.OperationalError:
        pass  # Колонка уже существует
    
    # Индексы для оптимизации
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_address_osm ON address(osm_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_assignment_district ON address_assignment(district_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_assignment_address ON address_assignment(address_id)')
    cursor.execute('CREATE INDEX IF NOT EXISTS idx_change_log_week ON address_change_log(week_number)')
    
    conn.commit()
    conn.close()


class Database:
    """Класс для работы с базой данных"""
    
    def __init__(self):
        self.db_path = DATABASE_PATH
    
    def get_connection(self):
        """Получить соединение с БД"""
        conn = sqlite3.connect(self.db_path, timeout=30.0)
        conn.row_factory = sqlite3.Row  # Для доступа по именам колонок
        return conn
    
    # ========== КОРПУСЫ ==========
    
    def create_corpus(self, name: str, description: str, latitude: float, 
                     longitude: float, address: str, polygon_geojson: Optional[str] = None) -> int:
        """Создать корпус"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO corpus (name, description, latitude, longitude, address, polygon_geojson)
            VALUES (?, ?, ?, ?, ?, ?)
        ''', (name, description, latitude, longitude, address, polygon_geojson))
        corpus_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return corpus_id
    
    def get_all_corpus(self) -> List[Dict]:
        """Получить все корпусы"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM corpus ORDER BY created_at DESC')
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def get_corpus(self, corpus_id: int) -> Optional[Dict]:
        """Получить корпус по ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM corpus WHERE id = ?', (corpus_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    
    def update_corpus(self, corpus_id: int, name: str, description: str, 
                     address: str, polygon_geojson: Optional[str] = None):
        """Обновить корпус"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE corpus 
            SET name = ?, description = ?, address = ?, polygon_geojson = ?, 
                updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (name, description, address, polygon_geojson, corpus_id))
        conn.commit()
        conn.close()
    
    def delete_corpus(self, corpus_id: int):
        """Удалить корпус"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM corpus WHERE id = ?', (corpus_id,))
        conn.commit()
        conn.close()
    
    # ========== ВРАЧЕБНЫЕ УЧАСТКИ ==========
    
    def create_district(self, name: str, description: str, color: str, 
                       corpus_id: int, polygon_geojson: Optional[str] = None) -> int:
        """Создать участок"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            INSERT INTO medical_district (name, description, color, corpus_id, polygon_geojson)
            VALUES (?, ?, ?, ?, ?)
        ''', (name, description, color, corpus_id, polygon_geojson))
        district_id = cursor.lastrowid
        conn.commit()
        conn.close()
        return district_id
    
    def get_all_districts(self, corpus_id: Optional[int] = None) -> List[Dict]:
        """Получить все участки, опционально отфильтрованные по корпусу"""
        conn = self.get_connection()
        cursor = conn.cursor()
        if corpus_id:
            cursor.execute('''
                SELECT md.*, c.name as corpus_name,
                       (SELECT COUNT(*) FROM address_assignment aa WHERE aa.district_id = md.id AND aa.is_active = 1) as address_count
                FROM medical_district md
                JOIN corpus c ON md.corpus_id = c.id
                WHERE md.corpus_id = ?
                ORDER BY md.created_at DESC
            ''', (corpus_id,))
        else:
            cursor.execute('''
                SELECT md.*, c.name as corpus_name,
                       (SELECT COUNT(*) FROM address_assignment aa WHERE aa.district_id = md.id AND aa.is_active = 1) as address_count
                FROM medical_district md
                JOIN corpus c ON md.corpus_id = c.id
                ORDER BY md.created_at DESC
            ''')
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def get_district(self, district_id: int) -> Optional[Dict]:
        """Получить участок по ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            SELECT md.*, c.name as corpus_name 
            FROM medical_district md
            JOIN corpus c ON md.corpus_id = c.id
            WHERE md.id = ?
        ''', (district_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    
    def update_district(self, district_id: int, name: str, description: str, 
                       color: str, corpus_id: int, polygon_geojson: Optional[str] = None):
        """Обновить участок"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE medical_district 
            SET name = ?, description = ?, color = ?, corpus_id = ?, 
                polygon_geojson = ?, updated_at = CURRENT_TIMESTAMP
            WHERE id = ?
        ''', (name, description, color, corpus_id, polygon_geojson, district_id))
        conn.commit()
        conn.close()
    
    def delete_district(self, district_id: int):
        """Удалить участок"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('DELETE FROM medical_district WHERE id = ?', (district_id,))
        conn.commit()
        conn.close()
    
    # ========== АДРЕСА ==========
    
    def create_address(self, address: str, latitude: float, longitude: float,
                      osm_id: Optional[str] = None, source: str = 'manual',
                      polygon_geojson: Optional[str] = None) -> int:
        """Создать адрес"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Если есть osm_id, проверяем существование
        if osm_id:
            existing = self.get_address_by_osm_id(osm_id)
            if existing:
                conn.close()
                return existing['id']
        
        try:
            cursor.execute('''
                INSERT INTO address (address, latitude, longitude, osm_id, source, polygon_geojson)
                VALUES (?, ?, ?, ?, ?, ?)
            ''', (address, latitude, longitude, osm_id, source, polygon_geojson))
            address_id = cursor.lastrowid
            conn.commit()
            conn.close()
            return address_id
        except sqlite3.IntegrityError:
            # Если osm_id уже существует, получаем существующий адрес
            if osm_id:
                existing = self.get_address_by_osm_id(osm_id)
                if existing:
                    conn.close()
                    return existing['id']
            conn.close()
            raise
    
    def get_address_by_osm_id(self, osm_id: str) -> Optional[Dict]:
        """Получить адрес по OSM ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM address WHERE osm_id = ?', (osm_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    
    def get_all_addresses(self, district_id: Optional[int] = None) -> List[Dict]:
        """Получить все адреса, опционально отфильтрованные по участку"""
        conn = self.get_connection()
        cursor = conn.cursor()
        if district_id:
            cursor.execute('''
                SELECT a.*, aa.district_id, md.name as district_name, md.color as district_color
                FROM address a
                LEFT JOIN address_assignment aa ON a.id = aa.address_id
                LEFT JOIN medical_district md ON aa.district_id = md.id
                WHERE aa.district_id = ? AND aa.is_active = 1
            ''', (district_id,))
        else:
            cursor.execute('''
                SELECT a.*, aa.district_id, md.name as district_name, md.color as district_color
                FROM address a
                LEFT JOIN address_assignment aa ON a.id = aa.address_id AND aa.is_active = 1
                LEFT JOIN medical_district md ON aa.district_id = md.id
            ''')
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def get_address(self, address_id: int) -> Optional[Dict]:
        """Получить адрес по ID"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM address WHERE id = ?', (address_id,))
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    
    # ========== РАСПРЕДЕЛЕНИЕ ==========
    
    def assign_address_to_district(self, address_id: int, district_id: int, 
                                   source: str = 'manual') -> int:
        """Назначить адрес участку"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Проверяем, есть ли уже назначение
        cursor.execute('SELECT id, district_id FROM address_assignment WHERE address_id = ?', 
                      (address_id,))
        existing = cursor.fetchone()
        
        old_district_id = None
        if existing:
            old_district_id = existing['district_id']
            if old_district_id == district_id:
                conn.close()
                return existing['id']  # Уже назначен на этот участок
            
            # Обновляем существующее
            cursor.execute('''
                UPDATE address_assignment 
                SET district_id = ?, assignment_date = CURRENT_TIMESTAMP, 
                    source = ?, is_active = 1
                WHERE address_id = ?
            ''', (district_id, source, address_id))
            assignment_id = existing['id']
        else:
            # Создаем новое
            cursor.execute('''
                INSERT INTO address_assignment (address_id, district_id, source)
                VALUES (?, ?, ?)
            ''', (address_id, district_id, source))
            assignment_id = cursor.lastrowid
        
        # Логируем изменение
        week_number = datetime.now().isocalendar()[1]
        action = 'reassigned' if old_district_id else 'new'
        cursor.execute('''
            INSERT INTO address_change_log 
            (address_id, action, old_district_id, new_district_id, week_number)
            VALUES (?, ?, ?, ?, ?)
        ''', (address_id, action, old_district_id, district_id, week_number))
        
        conn.commit()
        conn.close()
        return assignment_id
    
    def batch_assign_addresses_to_district(self, address_data_list: List[Dict], district_id: int, source: str = 'manual') -> int:
        """Массовое назначение адресов участку в одной транзакции"""
        conn = self.get_connection()
        cursor = conn.cursor()
        saved_count = 0
        
        try:
            for addr_data in address_data_list:
                try:
                    # Проверяем наличие osm_id
                    osm_id = addr_data.get('osm_id', '')
                    if not osm_id:
                        osm_id = f"temp_{addr_data['lat']}_{addr_data['lon']}"
                    
                    # Проверяем, существует ли адрес (в той же транзакции)
                    address_id = None
                    if osm_id and not osm_id.startswith('temp_'):
                        cursor.execute('SELECT id FROM address WHERE osm_id = ?', (osm_id,))
                        existing = cursor.fetchone()
                        if existing:
                            address_id = existing['id']
                    
                    if not address_id:
                        # Создаем новый адрес
                        try:
                            cursor.execute('''
                                INSERT INTO address (address, latitude, longitude, osm_id, source, polygon_geojson)
                                VALUES (?, ?, ?, ?, ?, ?)
                            ''', (
                                addr_data.get('address', f"{addr_data['lat']:.6f}, {addr_data['lon']:.6f}"),
                                addr_data['lat'],
                                addr_data['lon'],
                                osm_id if not osm_id.startswith('temp_') else None,
                                source,
                                None
                            ))
                            address_id = cursor.lastrowid
                        except sqlite3.IntegrityError:
                            # Если osm_id уже существует (в другой транзакции), получаем существующий
                            if osm_id and not osm_id.startswith('temp_'):
                                cursor.execute('SELECT id FROM address WHERE osm_id = ?', (osm_id,))
                                existing = cursor.fetchone()
                                if existing:
                                    address_id = existing['id']
                                else:
                                    continue
                            else:
                                continue
                    
                    # Проверяем, есть ли уже назначение
                    cursor.execute('SELECT id, district_id FROM address_assignment WHERE address_id = ?', (address_id,))
                    existing_assignment = cursor.fetchone()
                    
                    if existing_assignment:
                        old_district_id = existing_assignment['district_id']
                        if old_district_id == district_id:
                            saved_count += 1
                            continue
                        
                        # Обновляем существующее
                        cursor.execute('''
                            UPDATE address_assignment 
                            SET district_id = ?, assignment_date = CURRENT_TIMESTAMP, 
                                source = ?, is_active = 1
                            WHERE address_id = ?
                        ''', (district_id, source, address_id))
                        assignment_id = existing_assignment['id']
                    else:
                        # Создаем новое назначение
                        cursor.execute('''
                            INSERT INTO address_assignment (address_id, district_id, source)
                            VALUES (?, ?, ?)
                        ''', (address_id, district_id, source))
                        assignment_id = cursor.lastrowid
                    
                    # Логируем изменение
                    week_number = datetime.now().isocalendar()[1]
                    action = 'reassigned' if existing_assignment else 'new'
                    old_district_id = existing_assignment['district_id'] if existing_assignment else None
                    cursor.execute('''
                        INSERT INTO address_change_log 
                        (address_id, action, old_district_id, new_district_id, week_number)
                        VALUES (?, ?, ?, ?, ?)
                    ''', (address_id, action, old_district_id, district_id, week_number))
                    
                    saved_count += 1
                except Exception as e:
                    print(f"Ошибка при сохранении адреса в батче: {e}")
                    import traceback
                    traceback.print_exc()
                    continue
            
            conn.commit()
            return saved_count
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()
    
    def unassign_address(self, address_id: int):
        """Убрать адрес с участка"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Получаем текущее назначение
        cursor.execute('SELECT district_id FROM address_assignment WHERE address_id = ?', 
                      (address_id,))
        existing = cursor.fetchone()
        
        if existing:
            old_district_id = existing['district_id']
            # Деактивируем
            cursor.execute('''
                UPDATE address_assignment 
                SET is_active = 0
                WHERE address_id = ?
            ''', (address_id,))
            
            # Логируем
            week_number = datetime.now().isocalendar()[1]
            cursor.execute('''
                INSERT INTO address_change_log 
                (address_id, action, old_district_id, new_district_id, week_number)
                VALUES (?, ?, ?, ?, ?)
            ''', (address_id, 'removed', old_district_id, None, week_number))
        
        conn.commit()
        conn.close()
    
    # ========== ОРГАНИЗАЦИЯ И ТЕРРИТОРИЯ ОБСЛУЖИВАНИЯ ==========
    
    def set_service_territory(self, name: str, polygon_geojson: str, org_name: Optional[str] = None) -> int:
        """Установить территорию обслуживания и организацию"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        # Проверяем, есть ли уже территория
        cursor.execute('SELECT id FROM service_territory LIMIT 1')
        existing = cursor.fetchone()
        
        if existing:
            cursor.execute('''
                UPDATE service_territory 
                SET name = ?, polygon_geojson = ?, org_name = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?
            ''', (name, polygon_geojson, org_name, existing['id']))
            territory_id = existing['id']
        else:
            cursor.execute('''
                INSERT INTO service_territory (name, polygon_geojson, org_name)
                VALUES (?, ?, ?)
            ''', (name, polygon_geojson, org_name))
            territory_id = cursor.lastrowid
        
        conn.commit()
        conn.close()
        return territory_id
    
    def get_service_territory(self) -> Optional[Dict]:
        """Получить территорию обслуживания и организацию"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('SELECT * FROM service_territory LIMIT 1')
        row = cursor.fetchone()
        conn.close()
        return dict(row) if row else None
    
    # ========== НОВЫЕ АДРЕСА ==========
    
    def get_new_addresses_for_week(self, week_number: Optional[int] = None) -> List[Dict]:
        """Получить новые адреса за неделю"""
        conn = self.get_connection()
        cursor = conn.cursor()
        
        if week_number is None:
            week_number = datetime.now().isocalendar()[1]
        
        cursor.execute('''
            SELECT a.*, acl.change_date, acl.week_number, acl.marked_as_reviewed
            FROM address_change_log acl
            JOIN address a ON acl.address_id = a.id
            WHERE acl.action = 'new' 
            AND acl.week_number = ?
            AND acl.marked_as_reviewed = 0
            ORDER BY acl.change_date DESC
        ''', (week_number,))
        rows = cursor.fetchall()
        conn.close()
        return [dict(row) for row in rows]
    
    def mark_address_as_reviewed(self, address_id: int):
        """Отметить адрес как просмотренный"""
        conn = self.get_connection()
        cursor = conn.cursor()
        cursor.execute('''
            UPDATE address_change_log 
            SET marked_as_reviewed = 1
            WHERE address_id = ? AND action = 'new'
        ''', (address_id,))
        conn.commit()
        conn.close()

