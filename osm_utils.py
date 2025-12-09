"""
Утилиты для работы с OpenStreetMap API (Nominatim и Overpass)
"""
import requests
import time
from typing import List, Dict, Optional, Tuple
from config import NOMINATIM_URL, OVERPASS_URLS, NOMINATIM_DELAY
import json

_last_request_time = 0
_last_overpass_error: Optional[str] = None


def _rate_limit():
    """Соблюдение rate limit для Nominatim (1 req/sec)"""
    global _last_request_time
    current_time = time.time()
    time_since_last = current_time - _last_request_time
    if time_since_last < NOMINATIM_DELAY:
        time.sleep(NOMINATIM_DELAY - time_since_last)
    _last_request_time = time.time()


def reverse_geocode(lat: float, lon: float) -> Optional[Dict]:
    """
    Обратное геокодирование: координаты -> адрес
    Использует Nominatim API
    """
    _rate_limit()
    
    try:
        url = f"{NOMINATIM_URL}/reverse"
        params = {
            'lat': lat,
            'lon': lon,
            'format': 'json',
            'addressdetails': 1,
            'accept-language': 'ru'
        }
        headers = {
            'User-Agent': 'MedicalDistrictApp/1.0'  # Требуется OSM
        }
        
        response = requests.get(url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        
        if 'address' not in data:
            return None
        
        address_parts = data['address']
        
        # ИСКЛЮЧАЕМ адреса без номера дома (только улицы)
        if 'house_number' not in address_parts:
            return None
        
        # Формируем полный адрес
        address_components = []
        if 'road' in address_parts:
            address_components.append(address_parts['road'])
        if 'house_number' in address_parts:
            address_components.append(address_parts['house_number'])
        if 'city' in address_parts:
            address_components.append(address_parts['city'])
        elif 'town' in address_parts:
            address_components.append(address_parts['town'])
        elif 'village' in address_parts:
            address_components.append(address_parts['village'])
        if 'postcode' in address_parts:
            address_components.append(address_parts['postcode'])
        
        full_address = ', '.join(address_components) if address_components else data.get('display_name', '')
        
        # Получаем координаты (могут быть строками или отсутствовать)
        lat = float(data.get('lat', lat))
        lon = float(data.get('lon', lon))
        
        return {
            'address': full_address,
            'display_name': data.get('display_name', ''),
            'osm_id': str(data.get('osm_id', '')),
            'osm_type': data.get('osm_type', ''),
            'lat': lat,
            'lon': lon,
            'house_number': address_parts.get('house_number', ''),
            'road': address_parts.get('road', '')
        }
    
    except Exception as e:
        print(f"Ошибка при обратном геокодировании: {e}")
        import traceback
        traceback.print_exc()
        return None


def forward_geocode(address: str) -> Optional[Dict]:
    """
    Прямое геокодирование: адрес -> координаты
    Использует Nominatim API
    """
    _rate_limit()
    
    try:
        url = f"{NOMINATIM_URL}/search"
        params = {
            'q': address,
            'format': 'json',
            'addressdetails': 1,
            'limit': 1,
            'accept-language': 'ru'
        }
        headers = {
            'User-Agent': 'MedicalDistrictApp/1.0'
        }
        
        response = requests.get(url, params=params, headers=headers, timeout=10)
        response.raise_for_status()
        
        data = response.json()
        if not data:
            return None
        
        result = data[0]
        return {
            'address': result.get('display_name', address),
            'lat': float(result['lat']),
            'lon': float(result['lon']),
            'osm_id': str(result.get('osm_id', '')),
            'osm_type': result.get('osm_type', '')
        }
    
    except Exception as e:
        print(f"Ошибка при прямом геокодировании: {e}")
        return None


def format_polygon_for_overpass(polygon_geojson: Dict) -> str:
    """
    Преобразовать GeoJSON полигон в формат для Overpass API
    Формат: "lat1 lon1 lat2 lon2 ..."
    GeoJSON использует [lon, lat], Overpass требует "lat lon"
    """
    if polygon_geojson['type'] != 'Polygon':
        raise ValueError("Ожидается Polygon в GeoJSON")
    
    coords = polygon_geojson['coordinates'][0]
    # GeoJSON: [lon, lat], Overpass: "lat lon"
    # Распаковываем как [lon, lat] из GeoJSON и форматируем как "lat lon" для Overpass
    coords_str = ' '.join([f"{coord_lat} {coord_lon}" for coord_lon, coord_lat in coords])
    return coords_str


def _set_overpass_error(msg: str):
    global _last_overpass_error
    _last_overpass_error = msg


def get_last_overpass_error() -> Optional[str]:
    return _last_overpass_error


def query_buildings_in_polygon(polygon_geojson: Dict) -> List[Dict]:
    """
    Запрос всех зданий внутри полигона через Overpass API
    Возвращает список адресов с координатами
    """
    global _last_overpass_error
    try:
        _last_overpass_error = None
        # Формируем bounding box для оптимизации запроса
        # В GeoJSON координаты в формате [lon, lat], для bbox нужны [south, west, north, east]
        coords = polygon_geojson['coordinates'][0]
        lats = [lat for lon, lat in coords]
        lons = [lon for lon, lat in coords]

        # Bounding box: [south, west, north, east]
        bbox = f"{min(lats)},{min(lons)},{max(lats)},{max(lons)}"

        # Форматируем полигон для Overpass
        poly_coords = format_polygon_for_overpass(polygon_geojson)

        # Overpass запрос с явным указанием JSON формата
        # ВАЖНО: 
        # - poly работает только с way, не с node или relation
        # - Не используем [bbox] вместе с poly, так как poly уже ограничивает область
        query = f"""[out:json][timeout:60];
(
  way["building"](poly:"{poly_coords}");
);
out center meta;"""
        
        print(f"Overpass запрос:\n{query}")
        print(f"Полигон координаты (первые 200 символов): {poly_coords[:200]}")

        last_exc = None
        for url in OVERPASS_URLS:
            try:
                print(f"Запрос к Overpass: {url}")
                response = requests.post(
                    url,
                    data={'data': query},
                    headers={
                        'User-Agent': 'MedicalDistrictApp/1.0',
                        'Content-Type': 'application/x-www-form-urlencoded'
                    },
                    timeout=60
                )
                
                # Проверяем статус код и выводим детали при ошибке
                if response.status_code != 200:
                    error_text = response.text[:1000] if response.text else "Пустой ответ"
                    print(f"❌ HTTP {response.status_code} от {url}")
                    print(f"Ответ сервера: {error_text}")
                    _set_overpass_error(f"{url}: HTTP {response.status_code} - {error_text[:200]}")
                    response.raise_for_status()
                
                response.raise_for_status()
                
                # Проверяем, что ответ не пустой и это JSON
                if not response.text or not response.text.strip():
                    print(f"Пустой ответ от {url}")
                    _set_overpass_error(f"{url}: пустой ответ")
                    continue
                
                # Проверяем content-type
                content_type = response.headers.get('content-type', '').lower()
                if 'json' not in content_type:
                    print(f"Неверный content-type от {url}: {content_type}, первые 200 символов ответа: {response.text[:200]}")
                    _set_overpass_error(f"{url}: получен {content_type} вместо JSON")
                    continue
                
                # Пытаемся распарсить JSON
                try:
                    data = response.json()
                except json.JSONDecodeError as json_err:
                    print(f"Ошибка парсинга JSON от {url}: {json_err}")
                    print(f"Первые 500 символов ответа: {response.text[:500]}")
                    _set_overpass_error(f"{url}: невалидный JSON - {str(json_err)}")
                    continue
                
                buildings = []

                if 'elements' in data:
                    for element in data['elements']:
                        # Получаем центр или координаты
                        lat = None
                        lon = None
                        
                        if element['type'] == 'way' and 'center' in element:
                            lat = element['center'].get('lat')
                            lon = element['center'].get('lon')
                        elif element['type'] == 'node':
                            lat = element.get('lat')
                            lon = element.get('lon')
                        
                        if lat is None or lon is None:
                            continue

                        # Пытаемся получить адрес через reverse geocoding
                        address_data = reverse_geocode(lat, lon)
                        osm_id = str(element.get('id', ''))
                        if not osm_id:
                            osm_id = f"temp_{lat}_{lon}"
                        
                        # Добавляем только адреса с номером дома (reverse_geocode вернет None если нет house_number)
                        if address_data:
                            buildings.append({
                                'osm_id': osm_id,
                                'osm_type': element.get('type', ''),
                                'address': address_data.get('address', f"{lat:.6f}, {lon:.6f}"),
                                'lat': lat,
                                'lon': lon,
                                'road': address_data.get('road', ''),
                                'house_number': address_data.get('house_number', '')
                            })
                        # Не добавляем адреса без номера дома

                if buildings:
                    print(f"✓ Успешно получено {len(buildings)} зданий от {url}")
                    return buildings
                else:
                    print(f"Нет зданий в ответе от {url}, пробуем следующий сервер")
                    continue
                    
            except requests.exceptions.RequestException as e:
                last_exc = e
                error_msg = f"{url}: {type(e).__name__}: {str(e)}"
                print(f"❌ Ошибка запроса к {url}: {error_msg}")
                _set_overpass_error(error_msg)
                continue
            except Exception as e:
                last_exc = e
                error_msg = f"{url}: {type(e).__name__}: {str(e)}"
                print(f"❌ Неожиданная ошибка при запросе к {url}: {error_msg}")
                import traceback
                traceback.print_exc()
                _set_overpass_error(error_msg)
                continue

        # Все серверы не сработали
        if _last_overpass_error:
            print(f"❌ Все серверы Overpass не ответили. Последняя ошибка: {_last_overpass_error}")
        else:
            print("❌ Все серверы Overpass не ответили (неизвестная ошибка)")
            _set_overpass_error("Все серверы Overpass недоступны")
        return []

    except Exception as e:
        _set_overpass_error(str(e))
        print(f"Ошибка при запросе зданий из Overpass: {e}")
        return []


def is_point_in_polygon(lat: float, lon: float, polygon_geojson: Dict) -> bool:
    """
    Проверить, находится ли точка внутри полигона
    Использует Shapely
    """
    try:
        from shapely.geometry import Point, Polygon
        
        coords = polygon_geojson['coordinates'][0]
        polygon = Polygon([(lon, lat) for lon, lat in coords])
        point = Point(lon, lat)
        
        return polygon.contains(point)
    
    except Exception as e:
        print(f"Ошибка при проверке точки в полигоне: {e}")
        return False

