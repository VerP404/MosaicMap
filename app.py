"""
Основное приложение Dash для управления врачебными участками
"""
import dash
from dash import dcc, html, Input, Output, State, callback, ctx
import dash_leaflet as dl
import dash_bootstrap_components as dbc
import json
from datetime import datetime
from typing import Optional
import os

from database import Database, init_database
from osm_utils import reverse_geocode, query_buildings_in_polygon, is_point_in_polygon, get_last_overpass_error
from config import DEFAULT_MAP_CENTER, DEFAULT_ZOOM, DEFAULT_DISTRICT_COLORS

# Исправляем проблему с отсутствующим dash_leaflet.dev.js
try:
    from fix_dash_leaflet import fix_dash_leaflet
    fix_dash_leaflet()
except Exception:
    pass  # Игнорируем ошибки при импорте

# Инициализация БД
init_database()
db = Database()

# Инициализация Dash приложения
external_stylesheets = [dbc.themes.BOOTSTRAP]
app = dash.Dash(
    __name__,
    external_stylesheets=external_stylesheets,
    suppress_callback_exceptions=True,
    # Явно отключаем dev bundles чтобы избежать ошибки с dash_leaflet.dev.js
    # Это заставляет Dash использовать только production версии JS файлов
)
app.title = "Система управления врачебными участками"

# Вспомогательная функция для создания таблицы корпусов
def create_corpus_table(corpus_list):
    """Создает таблицу корпусов"""
    if not corpus_list:
        return dbc.Table([
            html.Thead(html.Tr([
                html.Th("Название"),
                html.Th("Адрес"),
                html.Th("Координаты"),
                html.Th("Описание"),
                html.Th("Действия")
            ])),
            html.Tbody([
                html.Tr([
                    html.Td(colSpan=5, children=html.P("Корпусов пока нет", style={'textAlign': 'center', 'color': '#666'}))
                ])
            ])
        ], striped=True, bordered=True, hover=True, responsive=True, className="table-sm")
    
    return dbc.Table([
        html.Thead(html.Tr([
            html.Th("Название"),
            html.Th("Адрес"),
            html.Th("Координаты"),
            html.Th("Описание"),
            html.Th("Действия")
        ])),
        html.Tbody([
            html.Tr([
                html.Td(html.Strong(c['name'])),
                html.Td(c['address']),
                html.Td(f"{c['latitude']:.6f}, {c['longitude']:.6f}"),
                html.Td(c.get('description', '—')),
                html.Td(
                    html.Button(
                        'Удалить',
                        id={'type': 'delete-corpus', 'index': c['id']},
                        n_clicks=0,
                        style={**STYLES['button'], 'backgroundColor': '#f44336', 'padding': '5px 10px', 'fontSize': '12px'}
                    )
                )
            ])
            for c in corpus_list
        ])
    ], striped=True, bordered=True, hover=True, responsive=True, className="table-sm")


# Вспомогательная функция для создания таблицы адресов с сортировкой
def create_addresses_table(buildings, selected_values=None):
    """Создает таблицу адресов с сортировкой по улице и номеру дома"""
    import re
    
    def extract_street_and_number(address):
        """Извлекает улицу и номер дома из адреса для сортировки"""
        # Пытаемся найти номер дома (цифры в конце или после запятой)
        match = re.search(r'([^,]+?)(?:,\s*)?(\d+[А-Яа-я]?)?', address)
        if match:
            street = match.group(1).strip()
            number = match.group(2) if match.group(2) else ''
            # Для сортировки: сначала по улице, потом по номеру
            number_int = int(re.search(r'\d+', number).group()) if number and re.search(r'\d+', number) else 0
            return (street.lower(), number_int)
        return (address.lower(), 0)
    
    def parse_address(address_str):
        """Парсит адрес для отображения"""
        parts = address_str.split(',')
        if len(parts) >= 2:
            street_part = parts[0].strip()
            number_match = re.search(r'(\d+[А-Яа-я]?)', street_part)
            street = re.sub(r'\s*\d+[А-Яа-я]?\s*$', '', street_part).strip()
            number = number_match.group(1) if number_match else '—'
            city = parts[-1].strip() if len(parts) > 1 else '—'
            return street, number, city
        return address_str, '—', '—'
    
    # Сортируем адреса
    sorted_buildings = sorted(buildings, key=lambda b: extract_street_and_number(b['address']))
    
    # Определяем, какие адреса выбраны
    if selected_values is None:
        selected_values = [json.dumps(b) for b in sorted_buildings]  # По умолчанию все выбраны
    
    return dbc.Table([
        html.Thead(html.Tr([
            html.Th("✓", style={'width': '30px'}),
            html.Th("Улица"),
            html.Th("Номер дома"),
            html.Th("Город"),
            html.Th("Координаты")
        ])),
        html.Tbody([
            html.Tr([
                html.Td(
                    html.Div(
                        '✓' if json.dumps(b) in selected_values else '',
                        style={
                            'textAlign': 'center',
                            'fontSize': '18px',
                            'color': '#4CAF50' if json.dumps(b) in selected_values else '#ccc',
                            'cursor': 'pointer'
                        },
                        id={'type': 'address-check-indicator', 'index': i}
                    ),
                    style={'textAlign': 'center', 'verticalAlign': 'middle'}
                ),
                html.Td(parse_address(b['address'])[0]),
                html.Td(parse_address(b['address'])[1]),
                html.Td(parse_address(b['address'])[2]),
                html.Td(f"{b['lat']:.6f}, {b['lon']:.6f}", style={'fontSize': '11px'})
            ], style={'backgroundColor': '#e8f5e9' if json.dumps(b) in selected_values else 'transparent'})
            for i, b in enumerate(sorted_buildings)
        ])
    ], striped=True, bordered=True, hover=True, responsive=True, className="table-sm", style={'fontSize': '13px'})


# Вспомогательная функция для создания таблицы участков
def create_district_table(district_list):
    """Создает таблицу участков с возможностью редактирования"""
    if not district_list:
        return dbc.Table([
            html.Thead(html.Tr([
                html.Th("Цвет"),
                html.Th("Название"),
                html.Th("Корпус"),
                html.Th("Описание"),
                html.Th("Адресов"),
                html.Th("Действия")
            ])),
            html.Tbody([
                html.Tr([
                    html.Td(colSpan=6, children=html.P("Участков пока нет", style={'textAlign': 'center', 'color': '#666'}))
                ])
            ])
        ], striped=True, bordered=True, hover=True, responsive=True, className="table-sm")
    
    return dbc.Table([
        html.Thead(html.Tr([
            html.Th("Цвет"),
            html.Th("Название"),
            html.Th("Корпус"),
            html.Th("Описание"),
            html.Th("Адресов"),
            html.Th("Действия")
        ])),
        html.Tbody([
            html.Tr([
                html.Td(
                    html.Span('', style={
                        'display': 'inline-block',
                        'width': '20px',
                        'height': '20px',
                        'backgroundColor': d['color'],
                        'border': '1px solid #000',
                        'verticalAlign': 'middle'
                    })
                ),
                html.Td(html.Strong(d['name'])),
                html.Td(d.get('corpus_name', 'N/A')),
                html.Td(d.get('description', '—')),
                html.Td(str(d.get('address_count', 0))),
                html.Td([
                    html.Button(
                        'На карте',
                        id={'type': 'edit-district-map', 'index': d['id']},
                        n_clicks=0,
                        style={**STYLES['button'], 'backgroundColor': '#2196F3', 'padding': '5px 10px', 'fontSize': '12px', 'marginRight': '5px'}
                    ),
                    html.Button(
                        'Удалить',
                        id={'type': 'delete-district', 'index': d['id']},
                        n_clicks=0,
                        style={**STYLES['button'], 'backgroundColor': '#f44336', 'padding': '5px 10px', 'fontSize': '12px'}
                    )
                ])
            ])
            for d in district_list
        ])
    ], striped=True, bordered=True, hover=True, responsive=True, className="table-sm")

# Вспомогательная функция для создания списка участков
def create_district_list_html(district_list):
    """Создает HTML список участков"""
    return html.Ul([
        html.Li([
            html.Div([
                html.Span('', style={
                    'display': 'inline-block',
                    'width': '20px',
                    'height': '20px',
                    'backgroundColor': d['color'],
                    'border': '1px solid #000',
                    'marginRight': '10px',
                    'verticalAlign': 'middle'
                }),
                html.Strong(f"{d['name']}"),
                html.P(f"Корпус: {d.get('corpus_name', 'N/A')}"),
                html.P(f"Описание: {d.get('description', '')}"),
                html.Button(
                    'Удалить',
                    id={'type': 'delete-district', 'index': d['id']},
                    n_clicks=0,
                    style={**STYLES['button'], 'backgroundColor': '#f44336', 'padding': '5px 10px'}
                )
            ], style={'display': 'flex', 'alignItems': 'center'})
        ])
        for d in district_list
    ])

# Стили
STYLES = {
    'container': {
        'padding': '20px',
        'fontFamily': 'Arial, sans-serif'
    },
    'form-group': {
        'marginBottom': '15px'
    },
    'button': {
        'padding': '10px 20px',
        'margin': '5px',
        'cursor': 'pointer',
        'backgroundColor': '#4CAF50',
        'color': 'white',
        'border': 'none',
        'borderRadius': '4px'
    },
    'input': {
        'width': '100%',
        'padding': '8px',
        'marginBottom': '10px',
        'borderRadius': '4px',
        'border': '1px solid #ddd'
    },
    'map-container': {
        'width': '100%',
        'height': '600px',
        'marginTop': '20px'
    }
}


def create_corpus_tab():
    """Вкладка управления корпусами"""
    corpus_list = db.get_all_corpus()
    
    return html.Div([
        html.H2("Управление корпусами"),
        
        html.Div([
            html.Div([
                html.H3("Создать новый корпус"),
                dcc.Input(
                    id='corpus-name-input',
                    placeholder='Название корпуса',
                    value='',
                    style=STYLES['input']
                ),
                dcc.Textarea(
                    id='corpus-desc-input',
                    placeholder='Описание',
                    value='',
                    style={**STYLES['input'], 'height': '80px'}
                ),
                html.P(html.Strong("Кликните на карте справа, чтобы выбрать точку для корпуса"), 
                       style={'color': '#2196F3', 'marginBottom': '10px'}),
                html.Div(id='corpus-selected-address', style={'margin': '10px 0'}),
                html.Button(
                    'Создать корпус',
                    id='corpus-create-btn',
                    n_clicks=0,
                    style=STYLES['button']
                ),
                html.Div(id='corpus-message'),
            ], style={'width': '30%', 'display': 'inline-block', 'verticalAlign': 'top', 'paddingRight': '20px'}),
            
            html.Div([
                html.H3("Карта"),
                dl.Map(
                    id='corpus-map',
                    center=DEFAULT_MAP_CENTER,
                    zoom=DEFAULT_ZOOM,
                    children=[
                        dl.TileLayer(),
                        dl.FeatureGroup(id='corpus-feature-group'),
                        dl.FeatureGroup(
                            id='corpus-draw-group',
                            children=[
                                dl.EditControl(
                                    id='corpus-edit-control',
                                    draw=dict(
                                        polygon=False,
                                        polyline=False,
                                        rectangle=False,
                                        circle=False,
                                        marker=True,  # Только маркер для корпусов
                                        circlemarker=False
                                    ),
                                    position='topleft'
                                ),
                            ]
                        ),
                    ],
                    style={'width': '100%', 'height': '500px'}
                ),
            ], style={'width': '68%', 'display': 'inline-block'}),
        ]),
        
        html.Hr(),
        html.H3("Список корпусов"),
        html.Div(id='corpus-list', children=create_corpus_table(corpus_list)),
        
        dcc.Store(id='corpus-selected-coords'),
        dcc.Store(id='corpus-refresh-trigger', data=0),
    ])


def create_district_tab():
    """Вкладка управления участками"""
    corpus_list = db.get_all_corpus()
    district_list = db.get_all_districts()
    
    return html.Div([
        html.H2("Управление участками"),
        
        html.Div([
            html.Div([
                html.H3("Создать новый участок"),
                dcc.Input(
                    id='district-name-input',
                    placeholder='Название участка',
                    value='',
                    style=STYLES['input']
                ),
                dcc.Textarea(
                    id='district-desc-input',
                    placeholder='Описание',
                    value='',
                    style={**STYLES['input'], 'height': '60px'}
                ),
                html.Label("Цвет участка:"),
                dcc.Input(
                    id='district-color-input',
                    type='text',
                    value=DEFAULT_DISTRICT_COLORS[0],
                    placeholder='#FF5733',
                    style={'width': '100%', 'marginBottom': '10px'}
                ),
                html.Div([
                    html.Button(
                        '',  # Пустой текст, только цвет
                        id={'type': 'color-btn', 'color': color},
                        n_clicks=0,
                        style={
                            'width': '40px',
                            'height': '40px',
                            'backgroundColor': color,
                            'border': '2px solid #000',
                            'margin': '5px',
                            'cursor': 'pointer',
                            'display': 'inline-block'
                        },
                        title=color
                    ) for color in DEFAULT_DISTRICT_COLORS[:10]
                ], style={'marginTop': '5px'}),
                html.Label("Корпус:"),
                dcc.Dropdown(
                    id='district-corpus-dropdown',
                    options=[{'label': c['name'], 'value': c['id']} for c in corpus_list],
                    placeholder='Выберите корпус',
                    style={'marginBottom': '10px'}
                ),
                html.Hr(),
                html.H4("Режим добавления зданий:"),
                html.Button(
                    'Режим ПОЛИГОН',
                    id='district-polygon-mode-btn',
                    n_clicks=0,
                    style={**STYLES['button'], 'backgroundColor': '#FF9800'}
                ),
                html.Button(
                    'Режим ТОЧКА',
                    id='district-point-mode-btn',
                    n_clicks=0,
                    style={**STYLES['button'], 'backgroundColor': '#9C27B0'}
                ),
                html.Div(id='district-mode-indicator', style={'margin': '10px 0', 'fontWeight': 'bold'}),
                html.Button(
                    'Создать участок',
                    id='district-create-btn',
                    n_clicks=0,
                    style=STYLES['button']
                ),
                html.Div(id='district-message'),
            ], style={'width': '30%', 'display': 'inline-block', 'verticalAlign': 'top', 'paddingRight': '20px'}),
            
            html.Div([
                html.H3("Карта участков"),
                dl.Map(
                    id='district-map',
                    center=DEFAULT_MAP_CENTER,
                    zoom=DEFAULT_ZOOM,
                    children=[
                        dl.TileLayer(),
                        dl.FeatureGroup(
                            id='district-draw-group',
                            children=[
                                dl.EditControl(
                                    id='district-edit-control',
                                    draw=dict(
                                        polygon=True,
                                        polyline=False,
                                        rectangle=True,
                                        circle=False,
                                        marker=True,
                                        circlemarker=False
                                    ),
                                    position='topleft'
                                ),
                            ]
                        ),
                    ],
                    style={'width': '100%', 'height': '600px'}
                ),
                dcc.Loading(
                    id="loading-addresses",
                    type="circle",
                    fullscreen=False,
                    children=html.Div(id='district-addresses-list', style={'marginTop': '20px'}),
                    style={'minHeight': '200px'}
                ),
            ], style={'width': '68%', 'display': 'inline-block'}),
        ]),
        
        html.Hr(),
        html.H3("Список участков"),
        html.Div(id='district-list', children=create_district_table(district_list)),
        
        dcc.Store(id='district-mode-store', data='none'),
        dcc.Store(id='district-selected-addresses-store'),
        # Заглушки, чтобы callbacks имели существующие компоненты до рисования полигона
        html.Div([
            dcc.Checklist(
                id='district-addresses-checklist',
                options=[],
                value=[]
            ),
            html.Button(
                'Сохранить выбранные адреса',
                id='save-selected-addresses',
                n_clicks=0
            )
        ], style={'display': 'none'}),
    ])


def create_main_map_tab():
    """Вкладка главной карты с визуализацией всех участков"""
    corpus_list = db.get_all_corpus()
    district_list = db.get_all_districts()
    addresses = db.get_all_addresses()
    
    # Создаем маркеры для всех адресов
    markers = []
    for addr in addresses:
        if addr.get('district_id'):
            markers.append(
                dl.CircleMarker(
                    center=[addr['latitude'], addr['longitude']],
                    radius=6,
                    color=addr.get('district_color', '#000'),
                    fillColor=addr.get('district_color', '#000'),
                    fillOpacity=0.8,
                    children=[
                        dl.Tooltip(addr['address']),
                        dl.Popup([
                            html.P(f"Адрес: {addr['address']}"),
                            html.P(f"Участок: {addr.get('district_name', 'Не назначен')}"),
                            html.Button(
                                'Редактировать',
                                id={'type': 'edit-address', 'index': addr['id']},
                                n_clicks=0,
                                style={**STYLES['button'], 'padding': '5px 10px', 'fontSize': '12px'}
                            ),
                            html.Button(
                                'Убрать с участка',
                                id={'type': 'unassign-address', 'index': addr['id']},
                                n_clicks=0,
                                style={**STYLES['button'], 'backgroundColor': '#f44336', 'padding': '5px 10px', 'fontSize': '12px'}
                            )
                        ])
                    ],
                    id={'type': 'address-marker', 'index': addr['id']}
                )
            )
    
    # Добавляем маркеры корпусов
    for corpus in corpus_list:
        markers.append(
            dl.Marker(
                position=[corpus['latitude'], corpus['longitude']],
                children=[
                    dl.Tooltip(f"Корпус: {corpus['name']}"),
                    dl.Popup([
                        html.P(f"Корпус: {corpus['name']}"),
                        html.P(f"Адрес: {corpus['address']}"),
                    ])
                ],
            )
        )
    
    return html.Div([
        html.H2("Карта участков"),
        
        html.Div([
            html.Label("Фильтр по корпусу:"),
            dcc.Dropdown(
                id='main-filter-corpus',
                options=[{'label': 'Все', 'value': 'all'}] + 
                        [{'label': c['name'], 'value': c['id']} for c in corpus_list],
                value='all',
                style={'width': '200px', 'marginBottom': '10px'}
            ),
            html.Label("Фильтр по участку:"),
            dcc.Dropdown(
                id='main-filter-district',
                options=[{'label': 'Все', 'value': 'all'}] + 
                        [{'label': d['name'], 'value': d['id']} for d in district_list],
                value='all',
                style={'width': '200px', 'marginBottom': '10px'}
            ),
        ], style={'marginBottom': '20px'}),
        
        dl.Map(
            id='main-map',
            center=DEFAULT_MAP_CENTER,
            zoom=DEFAULT_ZOOM,
            children=[
                dl.TileLayer(),
                dl.FeatureGroup(id='main-feature-group', children=markers),
            ],
            style={'width': '100%', 'height': '700px'}
        ),
        
        html.Div(id='main-map-message'),
    ])


def create_organization_tab():
    """Вкладка настройки организации"""
    territory = db.get_service_territory()
    
    return html.Div([
        html.H2("Настройка организации"),
        html.P("Задайте название организации и установите границы территории для еженедельного сканирования новых адресов"),
        
        html.Div([
            html.Div([
                html.Label("Название организации:"),
                dcc.Input(
                    id='organization-name-input',
                    placeholder='Название организации (например: Городская поликлиника №1)',
                    value=territory.get('org_name', '') if territory else '',
                    style=STYLES['input']
                ),
                html.Label("Название территории обслуживания:"),
                dcc.Input(
                    id='territory-name-input',
                    placeholder='Название территории (например: Город Воронеж)',
                    value=territory['name'] if territory else '',
                    style=STYLES['input']
                ),
                html.Button(
                    'Нарисовать полигон на карте',
                    id='territory-draw-btn',
                    n_clicks=0,
                    style={**STYLES['button'], 'backgroundColor': '#FF9800'}
                ),
                html.Button(
                    'Сохранить настройки',
                    id='organization-save-btn',
                    n_clicks=0,
                    style=STYLES['button']
                ),
                html.Div(id='organization-message'),
                
                html.Hr(),
                
                html.H4("Текущие настройки:"),
                html.Div(id='organization-info', children=[
                    html.P([
                        html.Strong("Организация: "),
                        territory.get('org_name', 'Не задана') if territory else 'Не задана'
                    ]),
                    html.P([
                        html.Strong("Территория: "),
                        territory['name'] if territory else 'Не установлена'
                    ]),
                    html.P([
                        html.Strong("Дата создания: "),
                        territory['created_at'] if territory else 'N/A'
                    ])
                ] if territory else html.Div([
                    html.P("Организация: Не задана"),
                    html.P("Территория: Не настроена")
                ])),
            ], style={'width': '30%', 'display': 'inline-block', 'verticalAlign': 'top', 'paddingRight': '20px'}),
            
            html.Div([
                html.H3("Карта территории"),
                dl.Map(
                    id='territory-map',
                    center=DEFAULT_MAP_CENTER,
                    zoom=DEFAULT_ZOOM,
                    children=[
                        dl.TileLayer(),
                        dl.FeatureGroup(
                            id='territory-draw-group',
                            children=[
                                dl.EditControl(
                                    id='territory-edit-control',
                                    draw=dict(
                                        polygon=True,
                                        polyline=False,
                                        rectangle=True,
                                        circle=False,
                                        marker=False,
                                        circlemarker=False
                                    ),
                                    position='topleft'
                                ),
                            ]
                        ),
                    ],
                    style={'width': '100%', 'height': '600px'}
                ),
            ], style={'width': '68%', 'display': 'inline-block'}),
        ]),
    ])


# Layout приложения
app.layout = dbc.Container([
    html.H1(
        "Система управления врачебными участками",
        style={'textAlign': 'center', 'color': '#333', 'marginBottom': '20px'}
    ),
    
    dcc.Tabs(
        id='main-tabs',
        value='tab-corpus',
        children=[
            dcc.Tab(label='Корпусы', value='tab-corpus'),
            dcc.Tab(label='Участки', value='tab-district'),
            dcc.Tab(label='Карта участков', value='tab-main-map'),
            dcc.Tab(label='Настройка организации', value='tab-organization'),
        ],
        className="mb-3"
    ),
    
    html.Div(id='tab-content'),
], fluid=True, style=STYLES['container'])


# Callback для отображения содержимого вкладок
@app.callback(
    Output('tab-content', 'children'),
    Input('main-tabs', 'value'),
    prevent_initial_call=False
)
def render_tab_content(tab):
    # Таб может быть None при первой загрузке
    if tab is None:
        tab = 'tab-corpus'
    
    try:
        if tab == 'tab-corpus':
            return create_corpus_tab()
        elif tab == 'tab-district':
            return create_district_tab()
        elif tab == 'tab-main-map':
            return create_main_map_tab()
        elif tab == 'tab-organization':
            return create_organization_tab()
        else:
            return create_corpus_tab()  # По умолчанию показываем корпусы
    except Exception as e:
        print(f"Ошибка при создании вкладки {tab}: {e}")
        return html.Div([html.P(f"Ошибка загрузки вкладки: {str(e)}")])


# ========== CALLBACKS ДЛЯ КОРПУСОВ ==========

# Callback для обновления маркеров корпусов на карте
@app.callback(
    Output('corpus-feature-group', 'children'),
    [Input('main-tabs', 'value'),
     Input('corpus-refresh-trigger', 'data'),
     Input('corpus-selected-coords', 'data')]
)
def update_corpus_markers(tab_value, refresh_trigger, selected_coords):
    """Обновляет маркеры всех корпусов на карте и выбранной точки"""
    if tab_value != 'tab-corpus':
        return dash.no_update
    
    corpus_list = db.get_all_corpus()
    markers = []
    
    # Добавляем маркер выбранной точки (если есть)
    if selected_coords and selected_coords.get('lat') and selected_coords.get('lon'):
        markers.append(
            dl.CircleMarker(
                center=[selected_coords['lat'], selected_coords['lon']],
                radius=10,
                color="red",
                fillColor="red",
                fillOpacity=0.8,
                weight=3,
                children=[
                    dl.Tooltip("Выбранная точка"),
                    dl.Popup([
                        html.P([html.Strong("Выбранная точка")]),
                        html.P(f"Координаты: {selected_coords['lat']:.6f}, {selected_coords['lon']:.6f}"),
                        html.P(f"Адрес: {selected_coords.get('address', 'Не определен')}")
                    ])
                ],
            )
        )
    
    # Добавляем маркеры всех корпусов
    for corpus in corpus_list:
        markers.append(
            dl.Marker(
                position=[corpus['latitude'], corpus['longitude']],
                children=[
                    dl.Tooltip(f"Корпус: {corpus['name']}"),
                    dl.Popup([
                        html.P([html.Strong("Корпус: "), corpus['name']]),
                        html.P([html.Strong("Адрес: "), corpus['address']]),
                        html.P([html.Strong("Описание: "), corpus.get('description', 'Нет')]),
                    ])
                ],
            )
        )
    
    return markers


@app.callback(
    [Output('corpus-selected-coords', 'data'),
     Output('corpus-selected-address', 'children')],
    [Input('corpus-map', 'click_lat_lng'),
     Input('corpus-edit-control', 'geojson')],
    prevent_initial_call=True
)
def corpus_map_click(click_lat_lng, geojson):
    """Обработка клика на карте или маркера из EditControl"""
    ctx_triggered = ctx.triggered_id if ctx.triggered else None
    
    # Если маркер нарисован через EditControl
    if ctx_triggered == 'corpus-edit-control' and geojson:
        try:
            # Ищем маркер в geojson
            marker_coords = None
            if geojson.get('type') == 'FeatureCollection':
                for feature in geojson.get('features', []):
                    geom = feature.get('geometry', {})
                    if geom.get('type') == 'Point':
                        coords = geom.get('coordinates', [])
                        if len(coords) >= 2:
                            marker_coords = {'lon': coords[0], 'lat': coords[1]}
                            break
            elif geojson.get('type') == 'Point':
                coords = geojson.get('coordinates', [])
                if len(coords) >= 2:
                    marker_coords = {'lon': coords[0], 'lat': coords[1]}
            
            if marker_coords:
                lat, lon = marker_coords['lat'], marker_coords['lon']
                address_data = reverse_geocode(lat, lon)
                
                if address_data:
                    coords_data = {'lat': lat, 'lon': lon, 'address': address_data['address']}
                    return (
                        coords_data,
                        html.P([
                            html.Strong("Выбранный адрес: "), 
                            address_data['address'],
                            html.Br(),
                            html.Small(f"Координаты: {lat:.6f}, {lon:.6f}", style={'color': '#666'})
                        ])
                    )
                
                coords_data = {'lat': lat, 'lon': lon}
                return coords_data, html.P([
                    html.Strong("Выбранные координаты: "),
                    f"{lat:.6f}, {lon:.6f}",
                    html.Br(),
                    html.Small("Адрес не определен", style={'color': '#666'})
                ])
        except Exception as e:
            print(f"Ошибка обработки маркера: {e}")
    
    # Игнорируем пустые значения
    if not click_lat_lng and not geojson:
        return dash.no_update, dash.no_update
    
    # Обычный клик на карте
    if ctx_triggered == 'corpus-map' and click_lat_lng:
        lat, lon = click_lat_lng
        print(f"Клик на карте: {lat}, {lon}")
        
        address_data = reverse_geocode(lat, lon)
        
        if address_data:
            coords_data = {'lat': lat, 'lon': lon, 'address': address_data['address']}
            return (
                coords_data,
                html.P([
                    html.Strong("Выбранный адрес: "), 
                    address_data['address'],
                    html.Br(),
                    html.Small(f"Координаты: {lat:.6f}, {lon:.6f}", style={'color': '#666'})
                ])
            )
        
        coords_data = {'lat': lat, 'lon': lon}
        return coords_data, html.P([
            html.Strong("Выбранные координаты: "),
            f"{lat:.6f}, {lon:.6f}",
            html.Br(),
            html.Small("Адрес не определен", style={'color': '#666'})
        ])
    
    return dash.no_update, dash.no_update


@app.callback(
    [Output('corpus-message', 'children'),
     Output('corpus-refresh-trigger', 'data'),
     Output('corpus-list', 'children'),
     Output('corpus-name-input', 'value', allow_duplicate=True),
     Output('corpus-desc-input', 'value', allow_duplicate=True),
     Output('corpus-selected-coords', 'data', allow_duplicate=True),
     Output('corpus-selected-address', 'children', allow_duplicate=True)],
    [Input('corpus-create-btn', 'n_clicks')],
    [State('corpus-name-input', 'value'),
     State('corpus-desc-input', 'value'),
     State('corpus-selected-coords', 'data'),
     State('corpus-refresh-trigger', 'data')],
    prevent_initial_call=True
)
def create_corpus(n_clicks, name, description, coords_data, refresh_trigger):
    if not n_clicks or not coords_data:
        return "", dash.no_update, dash.no_update, dash.no_update, dash.no_update, dash.no_update, dash.no_update
    
    if not name:
        return html.P("Введите название корпуса", style={'color': 'red'}), dash.no_update, dash.no_update, dash.no_update, dash.no_update, dash.no_update, dash.no_update
    
    try:
        address = coords_data.get('address', f"{coords_data['lat']:.6f}, {coords_data['lon']:.6f}")
        print(f"Создание корпуса: {name}, адрес: {address}")
        
        corpus_id = db.create_corpus(
            name=name,
            description=description or '',
            latitude=coords_data['lat'],
            longitude=coords_data['lon'],
            address=address
        )
        
        print(f"Корпус создан с ID: {corpus_id}")
        
        # Обновляем список корпусов
        corpus_list = db.get_all_corpus()
        print(f"Получено корпусов из БД: {len(corpus_list)}")
        
        corpus_list_html = create_corpus_table(corpus_list)
        
        print(f"Создан HTML для {len(corpus_list)} корпусов")
        
        # Возвращаем результат с триггером обновления маркеров и очищаем форму
        current_trigger = refresh_trigger if refresh_trigger is not None else 0
        
        # Проверяем, что список не пустой
        if not corpus_list:
            print("ПРЕДУПРЕЖДЕНИЕ: Список корпусов пуст после создания!")
        
        # Возвращаем результат и очищаем форму
        result = (
            html.P(f"Корпус '{name}' успешно создан (ID: {corpus_id})", style={'color': 'green'}),
            current_trigger + 1,  # Триггер обновления маркеров
            corpus_list_html,  # ВАЖНО: список обновляется
            '',    # Очищаем поле названия
            '',    # Очищаем поле описания
            {},    # Очищаем координаты (пустой dict, не None)
            ''     # Очищаем адрес
        )
        
        print(f"✓ Результат callback готов: список из {len(corpus_list)} корпусов возвращается")
        for c in corpus_list:
            print(f"  → Корпус #{c['id']}: {c['name']}")
        return result
    except Exception as e:
        import traceback
        print(f"ОШИБКА при создании корпуса: {e}")
        traceback.print_exc()
        
        # Даже при ошибке пытаемся показать текущий список
        try:
            corpus_list = db.get_all_corpus()
            corpus_list_html = create_corpus_table(corpus_list)
        except:
            corpus_list_html = html.P("Ошибка загрузки списка корпусов")
        
        return html.P(f"Ошибка: {str(e)}", style={'color': 'red'}), dash.no_update, corpus_list_html, dash.no_update, dash.no_update, dash.no_update, dash.no_update


# Callback для удаления корпуса
@app.callback(
    [Output('corpus-list', 'children', allow_duplicate=True),
     Output('corpus-refresh-trigger', 'data', allow_duplicate=True)],
    Input({'type': 'delete-corpus', 'index': dash.dependencies.ALL}, 'n_clicks'),
    prevent_initial_call=True
)
def delete_corpus(n_clicks_list):
    if not ctx.triggered:
        return dash.no_update, dash.no_update
    
    # Проверяем, что это реальный клик (n_clicks > 0)
    triggered_prop = ctx.triggered[0]['prop_id']
    if 'n_clicks' not in triggered_prop:
        return dash.no_update, dash.no_update
    
    # Получаем значение n_clicks для сработавшей кнопки
    try:
        n_clicks_value = ctx.triggered[0]['value']
        if not n_clicks_value or n_clicks_value == 0:
            # Это не реальный клик, а просто обновление компонента - игнорируем
            print(f"Игнорируем удаление: n_clicks = {n_clicks_value} (это не клик пользователя, а обновление компонента)")
            return dash.no_update, dash.no_update
        print(f"✓ Реальный клик на удаление: n_clicks = {n_clicks_value}")
    except Exception as e:
        print(f"Ошибка проверки n_clicks: {e}, проп_id: {ctx.triggered[0]['prop_id']}")
        # Если не можем проверить, лучше не удалять
        return dash.no_update, dash.no_update
    
    button_id = json.loads(ctx.triggered[0]['prop_id'].split('.')[0])
    corpus_id = button_id['index']
    
    print(f"УДАЛЕНИЕ КОРПУСА {corpus_id} - это реальный клик пользователя!")
    
    try:
        db.delete_corpus(corpus_id)
        print(f"Корпус {corpus_id} удален")
    except Exception as e:
        print(f"Ошибка удаления корпуса: {e}")
        return dash.no_update, dash.no_update
    
    # Обновляем список
    corpus_list = db.get_all_corpus()
    print(f"После удаления: корпусов в БД: {len(corpus_list)}")
    corpus_list_html = create_corpus_table(corpus_list)
    
    return corpus_list_html, 1  # Триггер обновления маркеров


# ========== CALLBACKS ДЛЯ УЧАСТКОВ ==========

@app.callback(
    Output('district-color-input', 'value', allow_duplicate=True),
    Input({'type': 'color-btn', 'color': dash.dependencies.ALL}, 'n_clicks'),
    prevent_initial_call=True
)
def select_color(n_clicks_list):
    """Обработка выбора цвета через кнопки"""
    if not ctx.triggered:
        return dash.no_update
    
    button_id = json.loads(ctx.triggered[0]['prop_id'].split('.')[0])
    selected_color = button_id['color']
    return selected_color


@app.callback(
    [Output('district-mode-store', 'data'),
     Output('district-mode-indicator', 'children')],
    [Input('district-polygon-mode-btn', 'n_clicks'),
     Input('district-point-mode-btn', 'n_clicks')]
)
def set_district_mode(polygon_clicks, point_clicks):
    if ctx.triggered_id == 'district-polygon-mode-btn':
        return 'polygon', html.P("Режим: ПОЛИГОН - нарисуйте полигон на карте", style={'color': '#FF9800'})
    elif ctx.triggered_id == 'district-point-mode-btn':
        return 'point', html.P("Режим: ТОЧКА - кликните на карте для выбора адреса", style={'color': '#9C27B0'})
    return 'none', ""


@app.callback(
    Output('district-addresses-list', 'children'),
    [Input('district-edit-control', 'geojson'),
     Input('district-mode-store', 'data')]
)
def process_polygon_for_addresses(geojson, mode):
    if mode != 'polygon':
        return ""
    
    if not geojson:
        return html.P("Нарисуйте полигон на карте", style={'color': '#666'})
    
    try:
        # Ищем полигон в geojson
        polygon_feature = None
        if geojson.get('type') == 'FeatureCollection':
            for feature in geojson.get('features', []):
                if feature.get('geometry', {}).get('type') == 'Polygon':
                    polygon_feature = feature['geometry']
                    break
        elif geojson.get('type') == 'Polygon':
            polygon_feature = geojson
        elif geojson.get('type') == 'Feature' and geojson.get('geometry', {}).get('type') == 'Polygon':
            polygon_feature = geojson['geometry']
        
        if not polygon_feature:
            return html.P("Нарисуйте полигон на карте", style={'color': '#666'})
        
        # Запрашиваем адреса в полигоне (dcc.Loading автоматически покажет спиннер при выполнении callback)
        print(f"Запрос адресов для полигона: {polygon_feature.get('type')}")
        buildings = query_buildings_in_polygon(polygon_feature)
        
        if not buildings:
            err = get_last_overpass_error()
            msg = "Адреса в полигоне не найдены"
            if err:
                msg += f" (Overpass: {err})"
            return html.P(msg, style={'color': 'red'})
        
        print(f"Получено {len(buildings)} адресов, формируем таблицу")
        
        # Сортируем адреса: сначала по улице, потом по номеру дома
        def sort_key(b):
            road = b.get('road', '')
            house = b.get('house_number', '')
            # Извлекаем число из номера дома для правильной сортировки
            try:
                house_num = int(''.join(filter(str.isdigit, house))) if house else 0
            except:
                house_num = 0
            return (road, house_num)
        
        buildings_sorted = sorted(buildings, key=sort_key)
        all_addresses_json = [json.dumps(b) for b in buildings_sorted]
        
        # Создаем таблицу с чекбоксами
        table_rows = []
        for i, b in enumerate(buildings_sorted):
            addr_json = json.dumps(b)
            table_rows.append(
                html.Tr([
                    html.Td(
                        dcc.Checklist(
                            id={'type': 'address-checkbox', 'index': i},
                            options=[{'label': '', 'value': addr_json}],
                            value=[addr_json],  # По умолчанию выбрано
                            style={'margin': 0},
                            inputStyle={'cursor': 'pointer'}
                        ),
                        style={'textAlign': 'center', 'verticalAlign': 'middle'}
                    ),
                    html.Td(b.get('road', ''), style={'padding': '5px', 'verticalAlign': 'middle'}),
                    html.Td(b.get('house_number', ''), style={'padding': '5px', 'verticalAlign': 'middle'}),
                    html.Td(f"{b['lat']:.6f}, {b['lon']:.6f}", style={'padding': '5px', 'fontSize': '12px', 'verticalAlign': 'middle'}),
                ])
            )
        
        return html.Div([
            html.H4(f"Найдено адресов: {len(buildings_sorted)}"),
            html.Div([
                html.Button(
                    'Выбрать все',
                    id='select-all-addresses',
                    n_clicks=0,
                    style={**STYLES['button'], 'padding': '5px 10px', 'marginRight': '10px'}
                ),
                html.Button(
                    'Снять все',
                    id='deselect-all-addresses',
                    n_clicks=0,
                    style={**STYLES['button'], 'padding': '5px 10px', 'backgroundColor': '#2196F3', 'marginRight': '10px'}
                ),
            ], style={'marginBottom': '10px'}),
            html.Div([
                dbc.Table([
                    html.Thead([
                        html.Tr([
                            html.Th("", style={'width': '30px'}),
                            html.Th("Улица"),
                            html.Th("Дом"),
                            html.Th("Координаты")
                        ])
                    ]),
                    html.Tbody(table_rows)
                ], bordered=True, hover=True, responsive=True, style={'marginTop': '10px', 'maxHeight': '400px', 'overflowY': 'auto'})
            ]),
            html.Button(
                'Сохранить выбранные адреса',
                id='save-selected-addresses',
                n_clicks=0,
                style={**STYLES['button'], 'marginTop': '10px'}
            ),
            dcc.Store(id='district-selected-addresses-store', data=all_addresses_json),
        ])
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return html.P(f"Ошибка: {str(e)}", style={'color': 'red'})


# Callback для "Выбрать все" / "Снять все"
@app.callback(
    Output('district-selected-addresses-store', 'data', allow_duplicate=True),
    [Input('select-all-addresses', 'n_clicks'),
     Input('deselect-all-addresses', 'n_clicks')],
    [State('district-selected-addresses-store', 'data')],
    prevent_initial_call=True
)
def toggle_all_addresses(select_clicks, deselect_clicks, current_data):
    if not ctx.triggered:
        return dash.no_update
    
    if ctx.triggered_id == 'deselect-all-addresses':
        return []
    
    # Для "Выбрать все" - возвращаем все адреса из Store (они уже все выбраны при создании)
    return current_data if current_data else []


@app.callback(
    [Output('district-message', 'children'),
     Output('district-list', 'children')],
    [Input('district-create-btn', 'n_clicks'),
     Input('save-selected-addresses', 'n_clicks'),
     Input('main-tabs', 'value')],
    [State('district-name-input', 'value'),
     State('district-desc-input', 'value'),
     State('district-color-input', 'value'),
     State('district-corpus-dropdown', 'value'),
     State('district-mode-store', 'data'),
     State('district-selected-addresses-store', 'data'),
     State('district-edit-control', 'geojson')],
    prevent_initial_call=True
)
def create_or_save_district(create_clicks, save_clicks, tab_value, name, description, 
                           color, corpus_id, mode, selected_addresses_json, geojson):
    # Если переключили вкладку, обновляем список участков
    if ctx.triggered and ctx.triggered_id == 'main-tabs':
        if tab_value == 'tab-district':
            district_list = db.get_all_districts()
            print(f"Переключение на вкладку участков: получено {len(district_list)} участков")
            district_list_html = create_district_table(district_list)
            return "", district_list_html
    
    if not ctx.triggered or ctx.triggered_id == 'main-tabs':
        return dash.no_update, dash.no_update
    
    # Обновляем список участков
    district_list = db.get_all_districts()
    print(f"Обновление списка участков: получено {len(district_list)} участков")
    district_list_html = create_district_table(district_list)
    
    if ctx.triggered_id == 'district-create-btn':
        if not name or not corpus_id:
            return html.P("Заполните название и выберите корпус", style={'color': 'red'}), district_list_html
        # Запрещаем создание без адресов при режиме полигона
        selected_addresses = selected_addresses_json if selected_addresses_json else []
        if mode == 'polygon':
            if not geojson:
                return html.P("Нарисуйте полигон и дождитесь списка адресов", style={'color': 'red'}), district_list_html
            if not selected_addresses:
                return html.P("Выберите хотя бы один адрес из списка перед созданием участка", style={'color': 'red'}), district_list_html
        if mode == 'none':
            return html.P("Сначала выберите режим добавления (полигон или точка) и адреса", style={'color': 'red'}), district_list_html
        
        try:
            polygon_str = None
            if geojson:
                polygon_str = json.dumps(geojson)
            
            district_id = db.create_district(
                name=name,
                description=description or '',
                color=color,
                corpus_id=corpus_id,
                polygon_geojson=polygon_str
            )
            
            # Если есть выбранные адреса в режиме полигона, сохраняем их - используем массовое сохранение
            saved_count = 0
            if mode == 'polygon' and selected_addresses:
                address_data_list = []
                for addr_json in selected_addresses:
                    try:
                        addr_data = json.loads(addr_json)
                        address_data_list.append(addr_data)
                    except Exception as e:
                        print(f"Ошибка при парсинге адреса: {e}")
                        continue
                
                # Массовое сохранение в одной транзакции
                saved_count = db.batch_assign_addresses_to_district(
                    address_data_list, 
                    district_id, 
                    source='polygon_import'
                )
            
            # Обновляем список после создания
            district_list = db.get_all_districts()
            print(f"После создания участка: получено {len(district_list)} участков из БД")
            district_list_html = create_district_table(district_list)
            
            if saved_count > 0:
                return html.P(f"Участок '{name}' создан (ID: {district_id}), сохранено {saved_count} адресов", style={'color': 'green'}), district_list_html
            else:
                return html.P(f"Участок '{name}' создан (ID: {district_id})", style={'color': 'green'}), district_list_html
        except Exception as e:
            # Обновляем список даже при ошибке
            import traceback
            traceback.print_exc()
            district_list = db.get_all_districts()
            district_list_html = create_district_table(district_list)
            return html.P(f"Ошибка: {str(e)}", style={'color': 'red'}), district_list_html
    
    elif ctx.triggered_id == 'save-selected-addresses':
        selected_addresses = selected_addresses_json if selected_addresses_json else []
        if not selected_addresses:
            district_list = db.get_all_districts()
            district_list_html = create_district_table(district_list)
            return html.P("Выберите адреса для добавления", style={'color': 'red'}), district_list_html
        
        if not name or not corpus_id:
            district_list = db.get_all_districts()
            district_list_html = create_district_table(district_list)
            return html.P("Сначала создайте участок", style={'color': 'red'}), district_list_html
        
        try:
            # Получаем или создаем участок
            districts = db.get_all_districts()
            district = next((d for d in districts if d['name'] == name), None)
            
            if not district:
                polygon_str = json.dumps(geojson) if geojson else None
                district_id = db.create_district(
                    name=name,
                    description=description or '',
                    color=color,
                    corpus_id=corpus_id,
                    polygon_geojson=polygon_str
                )
            else:
                district_id = district['id']
            
            # Сохраняем выбранные адреса - используем массовое сохранение в одной транзакции
            address_data_list = []
            for addr_json in selected_addresses:
                try:
                    addr_data = json.loads(addr_json)
                    address_data_list.append(addr_data)
                except Exception as e:
                    print(f"Ошибка при парсинге адреса: {e}")
                    continue
            
            # Массовое сохранение в одной транзакции
            saved_count = db.batch_assign_addresses_to_district(
                address_data_list, 
                district_id, 
                source='polygon_import'
            )
            
            # Обновляем список после сохранения адресов
            district_list = db.get_all_districts()
            print(f"После создания участка: получено {len(district_list)} участков")
            district_list_html = create_district_table(district_list)
            return html.P(f"Сохранено {saved_count} адресов на участок '{name}'", style={'color': 'green'}), district_list_html
        
        except Exception as e:
            # Обновляем список даже при ошибке
            import traceback
            traceback.print_exc()
            district_list = db.get_all_districts()
            district_list_html = create_district_table(district_list)
            return html.P(f"Ошибка: {str(e)}", style={'color': 'red'}), district_list_html
    
    return "", district_list_html


# Callback для режима точки - добавление адреса через точку
@app.callback(
    Output('district-message', 'children', allow_duplicate=True),
    Input('district-map', 'click_lat_lng'),
    [State('district-mode-store', 'data'),
     State('district-name-input', 'value'),
     State('district-corpus-dropdown', 'value'),
     State('district-color-input', 'value'),
     State('district-desc-input', 'value')],
    prevent_initial_call=True
)
def handle_point_mode_add(click_lat_lng, mode, name, corpus_id, color, description):
    if mode != 'point' or not click_lat_lng:
        return dash.no_update
    
    if not name or not corpus_id:
        return html.P("Сначала создайте участок", style={'color': 'red'})
    
    lat, lon = click_lat_lng
    address_data = reverse_geocode(lat, lon)
    
    if not address_data:
        return html.P("Не удалось определить адрес", style={'color': 'red'})
    
    try:
        # Получаем или создаем участок
        districts = db.get_all_districts()
        district = next((d for d in districts if d['name'] == name), None)
        
        if not district:
            district_id = db.create_district(
                name=name,
                description=description or '',
                color=color,
                corpus_id=corpus_id
            )
        else:
            district_id = district['id']
        
        # Проверяем наличие osm_id
        osm_id = address_data.get('osm_id', '')
        if not osm_id:
            osm_id = f"temp_{lat}_{lon}"
        
        # Проверяем, существует ли адрес
        existing = db.get_address_by_osm_id(osm_id) if osm_id and not osm_id.startswith('temp_') else None
        if existing:
            address_id = existing['id']
        else:
            address_id = db.create_address(
                address=address_data.get('address', f"{lat:.6f}, {lon:.6f}"),
                latitude=lat,
                longitude=lon,
                osm_id=osm_id if not osm_id.startswith('temp_') else None,
                source='point'
            )
        
        # Назначаем участку
        db.assign_address_to_district(address_id, district_id, source='point_manual')
        
        return html.P(f"Адрес '{address_data.get('address', 'не определен')}' добавлен на участок '{name}'", 
                     style={'color': 'green'})
    
    except Exception as e:
        import traceback
        traceback.print_exc()
        return html.P(f"Ошибка: {str(e)}", style={'color': 'red'})


# Callback для редактирования участка на карте
@app.callback(
    [Output('district-map', 'center', allow_duplicate=True),
     Output('district-map', 'zoom', allow_duplicate=True),
     Output('district-edit-control', 'geojson', allow_duplicate=True)],
    Input({'type': 'edit-district-map', 'index': dash.dependencies.ALL}, 'n_clicks'),
    prevent_initial_call=True
)
def edit_district_on_map(n_clicks_list):
    """Переключает карту на участок для редактирования"""
    if not ctx.triggered:
        return dash.no_update, dash.no_update, dash.no_update
    
    button_id = json.loads(ctx.triggered[0]['prop_id'].split('.')[0])
    district_id = button_id['index']
    
    try:
        district = db.get_district(district_id)
        if district and district.get('polygon'):
            # Парсим полигон из JSON
            polygon_geojson = json.loads(district['polygon'])
            # Вычисляем центр полигона
            coords = polygon_geojson.get('coordinates', [[[]]])[0]
            if coords:
                lats = [lat for lon, lat in coords]
                lons = [lon for lon, lat in coords]
                center = [(min(lats) + max(lats)) / 2, (min(lons) + max(lons)) / 2]
                return center, 16, polygon_geojson  # Центр, зум, полигон для редактирования
    except Exception as e:
        print(f"Ошибка при загрузке участка для редактирования: {e}")
        import traceback
        traceback.print_exc()
    
    return dash.no_update, dash.no_update, dash.no_update


# Callback для удаления участка
@app.callback(
    Output('district-list', 'children', allow_duplicate=True),
    Input({'type': 'delete-district', 'index': dash.dependencies.ALL}, 'n_clicks'),
    prevent_initial_call=True
)
def delete_district(n_clicks_list):
    if not ctx.triggered:
        return dash.no_update
    
    button_id = json.loads(ctx.triggered[0]['prop_id'].split('.')[0])
    district_id = button_id['index']
    
    try:
        db.delete_district(district_id)
    except Exception as e:
        print(f"Ошибка удаления участка: {e}")
    
    # Обновляем список
    district_list = db.get_all_districts()
    return create_district_table(district_list)


# ========== CALLBACKS ДЛЯ ГЛАВНОЙ КАРТЫ ==========

@app.callback(
    Output('main-filter-district', 'options'),
    [Input('main-tabs', 'value')],
    prevent_initial_call=False
)
def update_main_map_district_filter(tab_value):
    """Обновление опций фильтра участков при изменении данных"""
    district_list = db.get_all_districts()
    return [{'label': 'Все', 'value': 'all'}] + [{'label': d['name'], 'value': d['id']} for d in district_list]


@app.callback(
    Output('main-feature-group', 'children'),
    [Input('main-filter-corpus', 'value'),
     Input('main-filter-district', 'value'),
     Input('main-tabs', 'value')]
)
def update_main_map(corpus_filter, district_filter, tab_value):
    """Обновление карты участков с фильтрами и цветами"""
    if tab_value != 'tab-main-map':
        return dash.no_update
    
    corpus_list = db.get_all_corpus()
    district_list = db.get_all_districts()
    addresses = db.get_all_addresses()
    
    # Фильтруем участки
    filtered_districts = district_list
    if corpus_filter and corpus_filter != 'all':
        filtered_districts = [d for d in filtered_districts if d.get('corpus_id') == corpus_filter]
    if district_filter and district_filter != 'all':
        filtered_districts = [d for d in filtered_districts if d['id'] == district_filter]
    
    # Получаем ID отфильтрованных участков
    filtered_district_ids = {d['id'] for d in filtered_districts}
    
    markers = []
    
    # Добавляем полигоны участков с цветами
    for district in filtered_districts:
        if district.get('polygon'):
            try:
                polygon_geojson = json.loads(district['polygon'])
                coords = polygon_geojson.get('coordinates', [])
                if coords and len(coords) > 0:
                    # Преобразуем координаты из [lon, lat] в [lat, lon] для Leaflet
                    positions = [[lat, lon] for lon, lat in coords[0]]
                    markers.append(
                        dl.Polygon(
                            positions=positions,
                            color=district.get('color', '#3388ff'),
                            fillColor=district.get('color', '#3388ff'),
                            fillOpacity=0.3,
                            weight=3,
                            children=[
                                dl.Tooltip(f"Участок: {district['name']}"),
                                dl.Popup([
                                    html.P([html.Strong("Участок: "), district['name']]),
                                    html.P([html.Strong("Корпус: "), district.get('corpus_name', 'N/A')]),
                                    html.P([html.Strong("Адресов: "), str(district.get('address_count', 0))]),
                                ])
                            ]
                        )
                    )
            except Exception as e:
                print(f"Ошибка при добавлении полигона участка {district['id']}: {e}")
    
    # Добавляем маркеры адресов с цветами участков
    for addr in addresses:
        if addr.get('district_id') and addr['district_id'] in filtered_district_ids:
            district = next((d for d in filtered_districts if d['id'] == addr['district_id']), None)
            color = district.get('color', '#000') if district else '#000'
            markers.append(
                dl.CircleMarker(
                    center=[addr['latitude'], addr['longitude']],
                    radius=6,
                    color=color,
                    fillColor=color,
                    fillOpacity=0.8,
                    weight=2,
                    children=[
                        dl.Tooltip(addr['address']),
                        dl.Popup([
                            html.P(f"Адрес: {addr['address']}"),
                            html.P(f"Участок: {addr.get('district_name', 'Не назначен')}"),
                        ])
                    ],
                    id={'type': 'address-marker', 'index': addr['id']}
                )
            )
    
    # Добавляем маркеры корпусов
    for corpus in corpus_list:
        markers.append(
            dl.Marker(
                position=[corpus['latitude'], corpus['longitude']],
                children=[
                    dl.Tooltip(f"Корпус: {corpus['name']}"),
                    dl.Popup([
                        html.P(f"Корпус: {corpus['name']}"),
                        html.P(f"Адрес: {corpus['address']}"),
                    ])
                ],
            )
        )
    
    return markers
    # Получаем адреса с фильтрацией
    if district_filter and district_filter != 'all':
        addresses = db.get_all_addresses(district_id=district_filter)
    elif corpus_filter and corpus_filter != 'all':
        # Фильтруем по корпусу через участки
        districts = db.get_all_districts(corpus_id=corpus_filter)
        district_ids = [d['id'] for d in districts]
        all_addresses = db.get_all_addresses()
        addresses = [a for a in all_addresses if a.get('district_id') in district_ids]
    else:
        addresses = db.get_all_addresses()
    
    # Получаем корпусы
    corpus_list = db.get_all_corpus()
    
    markers = []
    
    # Маркеры адресов
    for addr in addresses:
        if addr.get('district_id'):
            markers.append(
                dl.CircleMarker(
                    center=[addr['latitude'], addr['longitude']],
                    radius=6,
                    color=addr.get('district_color', '#000'),
                    fillColor=addr.get('district_color', '#000'),
                    fillOpacity=0.8,
                    children=[
                        dl.Tooltip(addr['address']),
                        dl.Popup([
                            html.P([html.Strong("Адрес: "), addr['address']]),
                            html.P([html.Strong("Участок: "), addr.get('district_name', 'Не назначен')]),
                            html.Button(
                                'Редактировать',
                                id={'type': 'edit-address', 'index': addr['id']},
                                n_clicks=0,
                                style={**STYLES['button'], 'padding': '5px 10px', 'fontSize': '12px'}
                            ),
                            html.Button(
                                'Убрать с участка',
                                id={'type': 'unassign-address', 'index': addr['id']},
                                n_clicks=0,
                                style={**STYLES['button'], 'backgroundColor': '#f44336', 'padding': '5px 10px', 'fontSize': '12px'}
                            )
                        ])
                    ],
                    id={'type': 'address-marker', 'index': addr['id']}
                )
            )
    
    # Маркеры корпусов
    for corpus in corpus_list:
        markers.append(
            dl.Marker(
                position=[corpus['latitude'], corpus['longitude']],
                children=[
                    dl.Tooltip(f"Корпус: {corpus['name']}"),
                    dl.Popup([
                        html.P([html.Strong("Корпус: "), corpus['name']]),
                        html.P([html.Strong("Адрес: "), corpus['address']]),
                    ])
                ],
            )
        )
    
    return markers


@app.callback(
    Output('main-map-message', 'children'),
    [Input({'type': 'unassign-address', 'index': dash.dependencies.ALL}, 'n_clicks'),
     Input({'type': 'edit-address', 'index': dash.dependencies.ALL}, 'n_clicks')],
    prevent_initial_call=True
)
def handle_address_actions(unassign_clicks, edit_clicks):
    if not ctx.triggered:
        return dash.no_update
    
    button_id = json.loads(ctx.triggered[0]['prop_id'].split('.')[0])
    address_id = button_id['index']
    
    if button_id['type'] == 'unassign-address':
        try:
            db.unassign_address(address_id)
            return html.P(f"Адрес убран с участка", style={'color': 'green'})
        except Exception as e:
            return html.P(f"Ошибка: {str(e)}", style={'color': 'red'})
    
    elif button_id['type'] == 'edit-address':
        # Получаем адрес и участки для выбора
        address = db.get_address(address_id)
        districts = db.get_all_districts()
        
        return html.Div([
            html.H4("Редактирование адреса"),
            html.P(f"Адрес: {address['address']}"),
            html.Label("Выберите участок:"),
            dcc.Dropdown(
                id='edit-address-district-dropdown',
                options=[{'label': d['name'], 'value': d['id']} for d in districts],
                placeholder='Выберите участок',
                style={'marginBottom': '10px'}
            ),
            html.Button(
                'Сохранить',
                id='save-address-edit',
                n_clicks=0,
                style=STYLES['button']
            ),
            dcc.Store(id='edit-address-id-store', data=address_id)
        ])
    
    return ""


@app.callback(
    Output('main-map-message', 'children', allow_duplicate=True),
    Input('save-address-edit', 'n_clicks'),
    [State('edit-address-district-dropdown', 'value'),
     State('edit-address-id-store', 'data')],
    prevent_initial_call=True
)
def save_address_edit(n_clicks, district_id, address_id):
    if not n_clicks or not district_id:
        return dash.no_update
    
    try:
        db.assign_address_to_district(address_id, district_id, source='edited')
        return html.P("Адрес успешно обновлен", style={'color': 'green'})
    except Exception as e:
        return html.P(f"Ошибка: {str(e)}", style={'color': 'red'})


# ========== CALLBACKS ДЛЯ ОРГАНИЗАЦИИ ==========

@app.callback(
    [Output('organization-message', 'children'),
     Output('organization-info', 'children')],
    Input('organization-save-btn', 'n_clicks'),
    [State('organization-name-input', 'value'),
     State('territory-name-input', 'value'),
     State('territory-edit-control', 'geojson')],
    prevent_initial_call=True
)
def save_organization(n_clicks, org_name, territory_name, geojson):
    if not n_clicks:
        return "", dash.no_update
    
    if not org_name:
        return html.P("Введите название организации", style={'color': 'red'}), dash.no_update
    
    if not territory_name:
        return html.P("Введите название территории", style={'color': 'red'}), dash.no_update
    
    polygon_str = None
    if geojson:
        try:
            # Ищем полигон в geojson
            polygon_feature = None
            if geojson.get('type') == 'FeatureCollection':
                for feature in geojson.get('features', []):
                    if feature.get('geometry', {}).get('type') == 'Polygon':
                        polygon_feature = feature['geometry']
                        break
            elif geojson.get('type') == 'Polygon':
                polygon_feature = geojson
            
            if polygon_feature:
                polygon_str = json.dumps(polygon_feature)
        except Exception:
            pass  # Полигон не обязателен
    
    try:
        territory_id = db.set_service_territory(territory_name, polygon_str or '{}', org_name)
        
        # Обновляем информацию об организации
        territory = db.get_service_territory()
        info = [
            html.P([
                html.Strong("Организация: "),
                territory.get('org_name', 'Не задана') if territory else 'Не задана'
            ]),
            html.P([
                html.Strong("Территория: "),
                territory['name'] if territory else 'Не установлена'
            ]),
            html.P([
                html.Strong("Дата создания: "),
                territory['created_at'] if territory else 'N/A'
            ])
        ] if territory else html.Div([
            html.P("Организация: Не задана"),
            html.P("Территория: Не настроена")
        ])
        
        return (
            html.P(f"Настройки организации успешно сохранены", style={'color': 'green'}),
            info
        )
    
    except Exception as e:
        return html.P(f"Ошибка: {str(e)}", style={'color': 'red'}), dash.no_update


@app.callback(
    Output('organization-info', 'children', allow_duplicate=True),
    Input('main-tabs', 'value'),
    prevent_initial_call=True
)
def load_territory_info(tab_value):
    if tab_value != 'tab-organization':
        return dash.no_update
    
    territory = db.get_service_territory()
    
    if not territory:
        return html.Div([
            html.P("Организация: Не задана"),
            html.P("Территория: Не настроена")
        ])
    
    try:
        info = [
            html.P([
                html.Strong("Организация: "),
                territory.get('org_name', 'Не задана')
            ]),
            html.P([
                html.Strong("Территория: "),
                territory['name']
            ]),
            html.P([
                html.Strong("Дата создания: "),
                territory['created_at']
            ])
        ]
        return info
    except Exception as e:
        print(f"Ошибка загрузки территории: {e}")
        return html.Div([
            html.P("Организация: Не задана"),
            html.P("Территория: Не настроена")
        ])


if __name__ == '__main__':
    # Режим разработки
    app.run(
        debug=True,
        dev_tools_hot_reload=True,
        dev_tools_ui=True,
        dev_tools_props_check=True,
        port=8050,
        host='0.0.0.0'
    )

