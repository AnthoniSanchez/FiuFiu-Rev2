"""Repositorios intercambiables para JSON y MySQL.

La interfaz utiliza las mismas operaciones (preparar, existe, cargar, guardar)
independientemente del tipo de almacenamiento. Las contraseñas nunca se
escriben en el archivo de preferencias.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile

from modelos import Marketplace
from persistencia import cargar as cargar_json, guardar as guardar_json


MYSQL_POR_DEFECTO = {
    'host': 'localhost', 'puerto': 3306, 'usuario': 'fiufiu_app',
    'base_datos': 'fiufiu',
}


class RepositorioJSON:
    """Almacena el estado de FIUFIU en un archivo JSON local."""

    nombre = 'JSON'

    def __init__(self, ruta: Path):
        self.ruta = Path(ruta)

    def preparar(self) -> None:
        """No requiere instalaciones ni tablas."""

    def existe(self) -> bool:
        return self.ruta.is_file()

    def cargar(self) -> Marketplace:
        return cargar_json(self.ruta)

    def guardar(self, market: Marketplace) -> None:
        guardar_json(market, self.ruta)


class RepositorioMySQL:
    """Almacena el estado de FIUFIU en tablas de MySQL.

    Importa el conector solo cuando se selecciona MySQL, para que JSON
    funcione incluso si mysql-connector-python no está instalado.
    """

    nombre = 'MySQL'

    def __init__(self, configuracion: dict):
        self.configuracion = dict(configuracion)

    def preparar(self) -> None:
        from persistencia_mysql import inicializar_bd
        inicializar_bd(self.configuracion)

    def existe(self) -> bool:
        from persistencia_mysql import existe_guardado_mysql
        return existe_guardado_mysql(self.configuracion)

    def cargar(self) -> Marketplace:
        from persistencia_mysql import cargar_mysql
        return cargar_mysql(self.configuracion)

    def guardar(self, market: Marketplace) -> None:
        from persistencia_mysql import guardar_mysql
        guardar_mysql(market, self.configuracion)


def leer_preferencias(ruta: Path) -> dict:
    """Lee el backend elegido; sin preferencias previas, se inicia en JSON."""
    ruta = Path(ruta)
    if not ruta.exists():
        return {'modo': 'json', 'mysql': dict(MYSQL_POR_DEFECTO)}
    with ruta.open('r', encoding='utf-8') as archivo:
        datos = json.load(archivo)
    if not isinstance(datos, dict) or datos.get('modo') not in ('json', 'mysql'):
        raise ValueError('El archivo de preferencias de almacenamiento es inválido.')
    opciones = datos.get('mysql', {})
    if not isinstance(opciones, dict):
        raise ValueError('Las preferencias de MySQL son inválidas.')
    mysql = dict(MYSQL_POR_DEFECTO)
    for campo in MYSQL_POR_DEFECTO:
        if campo in opciones:
            mysql[campo] = opciones[campo]
    mysql['puerto'] = int(mysql['puerto'])
    if mysql['puerto'] < 1 or mysql['puerto'] > 65535:
        raise ValueError('El puerto de MySQL debe estar entre 1 y 65535.')
    for campo in ('host', 'usuario', 'base_datos'):
        if not isinstance(mysql[campo], str) or not mysql[campo].strip():
            raise ValueError(f'Falta {campo} en la configuración de MySQL.')
    return {'modo': datos['modo'], 'mysql': mysql}


def guardar_preferencias(ruta: Path, modo: str, mysql: dict) -> None:
    """Guarda modo y dirección, nunca la contraseña. Escritura atómica."""
    if modo not in ('json', 'mysql'):
        raise ValueError('El tipo de almacenamiento no es válido.')
    opciones = {k: mysql[k] for k in MYSQL_POR_DEFECTO}
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    temporal = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8',
                                         dir=ruta.parent, suffix='.tmp',
                                         delete=False) as archivo:
            temporal = Path(archivo.name)
            json.dump({'modo': modo, 'mysql': opciones}, archivo,
                      ensure_ascii=False, indent=2)
            archivo.write('\n')
        os.replace(temporal, ruta)
    finally:
        if temporal and temporal.exists():
            temporal.unlink()
