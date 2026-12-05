"""Almacenamiento relacional de FIUFIU en MySQL.

Pensado para una sola instancia de la aplicación abierta a la vez.
Guarda el estado completo en una transacción, sin cambiar modelos.py.
Se usa únicamente cuando el usuario selecciona MySQL.
"""
from __future__ import annotations

import os

from modelos import Marketplace
from persistencia import exportar_datos, importar_datos, VERSION_FORMATO


# Las credenciales se leen de variables de entorno; no se guardan en el código.
def _conexion(configuracion: dict | None = None):
    """Abre una conexión; admite credenciales temporales entregadas por GUI."""
    try:
        import mysql.connector
    except ImportError as exc:
        raise RuntimeError(
            'Falta mysql-connector-python. Ejecuta: py -m pip install -r requirements.txt'
        ) from exc

    config = configuracion or {}
    clave = config.get('password')
    if clave is None:
        clave = os.getenv('FIUFIU_DB_PASSWORD')
    if clave is None:
        raise RuntimeError('Indica la contraseña de MySQL en la configuración.')
    return mysql.connector.connect(
        host=config.get('host', os.getenv('FIUFIU_DB_HOST', 'localhost')),
        port=int(config.get('puerto', os.getenv('FIUFIU_DB_PORT', '3306'))),
        user=config.get('usuario', os.getenv('FIUFIU_DB_USER', 'fiufiu_app')),
        password=clave,
        database=config.get('base_datos', os.getenv('FIUFIU_DB_NAME', 'fiufiu')),
        connection_timeout=10,
        autocommit=False,
        charset='utf8mb4',
    )


# Cada elemento de la lista es una tabla real de MySQL, con claves foráneas.
ESQUEMA = [
    '''CREATE TABLE IF NOT EXISTS usuarios (
        id VARCHAR(64) PRIMARY KEY,
        nombre VARCHAR(150) NOT NULL,
        correo VARCHAR(254) NOT NULL,
        saldo_ventas BIGINT NOT NULL DEFAULT 0
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS articulos (
        codigo VARCHAR(64) PRIMARY KEY,
        nombre VARCHAR(200) NOT NULL,
        precio BIGINT NOT NULL,
        stock INT NOT NULL,
        vendedor_id VARCHAR(64) NOT NULL,
        tipo VARCHAR(15) NOT NULL,
        meses_garantia INT NULL,
        estado_conservacion VARCHAR(255) NULL,
        FOREIGN KEY (vendedor_id) REFERENCES usuarios(id)
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS favoritos (
        usuario_id VARCHAR(64) NOT NULL,
        articulo_codigo VARCHAR(64) NOT NULL,
        PRIMARY KEY (usuario_id, articulo_codigo),
        FOREIGN KEY (usuario_id) REFERENCES usuarios(id),
        FOREIGN KEY (articulo_codigo) REFERENCES articulos(codigo)
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS carrito_items (
        usuario_id VARCHAR(64) NOT NULL,
        articulo_codigo VARCHAR(64) NOT NULL,
        cantidad INT NOT NULL,
        precio_unitario BIGINT NOT NULL,
        PRIMARY KEY (usuario_id, articulo_codigo),
        FOREIGN KEY (usuario_id) REFERENCES usuarios(id),
        FOREIGN KEY (articulo_codigo) REFERENCES articulos(codigo)
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS transacciones (
        id VARCHAR(64) PRIMARY KEY,
        comprador_id VARCHAR(64) NOT NULL,
        estado_pago VARCHAR(30) NOT NULL,
        estado_envio VARCHAR(30) NOT NULL,
        metodo_pago_tipo VARCHAR(50) NULL,
        metodo_pago_saldo BIGINT NULL,
        FOREIGN KEY (comprador_id) REFERENCES usuarios(id)
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS transaccion_items (
        transaccion_id VARCHAR(64) NOT NULL,
        articulo_codigo VARCHAR(64) NOT NULL,
        cantidad INT NOT NULL,
        precio_unitario BIGINT NOT NULL,
        PRIMARY KEY (transaccion_id, articulo_codigo),
        FOREIGN KEY (transaccion_id) REFERENCES transacciones(id),
        FOREIGN KEY (articulo_codigo) REFERENCES articulos(codigo)
    ) ENGINE=InnoDB''',
    '''CREATE TABLE IF NOT EXISTS configuracion (
        id TINYINT PRIMARY KEY,
        version_formato INT NOT NULL,
        siguiente_transaccion INT NOT NULL
    ) ENGINE=InnoDB''',
]


def inicializar_bd(configuracion: dict | None = None) -> None:
    """Crea las tablas si no existen (la base fiufiu se crea previamente)."""
    conexion = _conexion(configuracion)
    try:
        cursor = conexion.cursor()
        try:
            for instruccion in ESQUEMA:
                cursor.execute(instruccion)
            conexion.commit()
        finally:
            cursor.close()
    finally:
        conexion.close()


def existe_guardado_mysql(configuracion: dict | None = None) -> bool:
    """Indica si MySQL ya contiene un estado de FIUFIU guardado."""
    conexion = _conexion(configuracion)
    try:
        cursor = conexion.cursor()
        try:
            cursor.execute('SELECT 1 FROM configuracion WHERE id = 1')
            return cursor.fetchone() is not None
        finally:
            cursor.close()
    finally:
        conexion.close()


def guardar_mysql(market: Marketplace, configuracion: dict | None = None) -> None:
    """Actualiza todas las tablas como una sola operación (COMMIT/ROLLBACK).

    Este método sigue el modelo actual de FIUFIU, en el cual todos los cambios
    se realizan en memoria y se guardan después de cada acción. No es un
    método adecuado para varias instancias editando simultáneamente.
    """
    datos = exportar_datos(market)
    conexion = _conexion(configuracion)
    try:
        cursor = conexion.cursor()
        try:
            # Eliminar primero dependientes para respetar las claves foráneas.
            for tabla in ('transaccion_items', 'favoritos', 'carrito_items',
                          'transacciones', 'articulos', 'usuarios', 'configuracion'):
                cursor.execute('DELETE FROM ' + tabla)

            if datos['usuarios']:
                cursor.executemany(
                    'INSERT INTO usuarios (id, nombre, correo, saldo_ventas) '
                    'VALUES (%s, %s, %s, %s)',
                    [(u['id'], u['nombre'], u['correo'], u['saldo_ventas'])
                     for u in datos['usuarios']],
                )

            if datos['articulos']:
                cursor.executemany(
                    'INSERT INTO articulos (codigo, nombre, precio, stock, '
                    'vendedor_id, tipo, meses_garantia, estado_conservacion) '
                    'VALUES (%s, %s, %s, %s, %s, %s, %s, %s)',
                    [(a['codigo'], a['nombre'], a['precio'], a['stock'],
                      a['vendedor'], a['tipo'], a.get('meses_garantia'),
                      a.get('estado_conservacion')) for a in datos['articulos']],
                )

            favoritos = [(u['id'], cod) for u in datos['usuarios']
                         for cod in u['favoritos']]
            if favoritos:
                cursor.executemany(
                    'INSERT INTO favoritos (usuario_id, articulo_codigo) '
                    'VALUES (%s, %s)', favoritos)

            carrito = [(u['id'], i['articulo'], i['cantidad'], i['precio_unitario'])
                       for u in datos['usuarios'] for i in u['carrito']]
            if carrito:
                cursor.executemany(
                    'INSERT INTO carrito_items (usuario_id, articulo_codigo, '
                    'cantidad, precio_unitario) VALUES (%s, %s, %s, %s)', carrito)

            if datos['transacciones']:
                cursor.executemany(
                    'INSERT INTO transacciones (id, comprador_id, estado_pago, '
                    'estado_envio, metodo_pago_tipo, metodo_pago_saldo) '
                    'VALUES (%s, %s, %s, %s, %s, %s)',
                    [(t['id'], t['comprador'], t['estado_pago'], t['estado_envio'],
                      t['metodo_pago']['tipo'] if t['metodo_pago'] else None,
                      t['metodo_pago']['saldo'] if t['metodo_pago'] else None)
                     for t in datos['transacciones']],
                )
            lineas = [(t['id'], i['articulo'], i['cantidad'], i['precio_unitario'])
                      for t in datos['transacciones'] for i in t['items']]
            if lineas:
                cursor.executemany(
                    'INSERT INTO transaccion_items (transaccion_id, articulo_codigo, '
                    'cantidad, precio_unitario) VALUES (%s, %s, %s, %s)', lineas)

            cursor.execute(
                'INSERT INTO configuracion '
                '(id, version_formato, siguiente_transaccion) VALUES (1, %s, %s)',
                (datos['version'], datos['siguiente_transaccion']),
            )
            conexion.commit()
        except Exception:
            conexion.rollback()
            raise
        finally:
            cursor.close()
    finally:
        conexion.close()


def cargar_mysql(configuracion: dict | None = None) -> Marketplace:
    """Reconstruye todos los objetos del programa desde las tablas de MySQL."""
    conexion = _conexion(configuracion)
    try:
        cursor = conexion.cursor(dictionary=True)
        try:
            cursor.execute('SELECT version_formato, siguiente_transaccion '
                           'FROM configuracion WHERE id = 1')
            cfg = cursor.fetchone()
            if cfg is None:
                raise ValueError('No existe un guardado de FIUFIU en MySQL.')
            if cfg['version_formato'] != VERSION_FORMATO:
                raise ValueError('La versión del formato de FIUFIU es incompatible.')

            cursor.execute('SELECT id, nombre, correo, saldo_ventas FROM usuarios')
            usuarios = [dict(id=u['id'], nombre=u['nombre'], correo=u['correo'],
                             saldo_ventas=u['saldo_ventas'], favoritos=[], carrito=[])
                        for u in cursor.fetchall()]
            mapa_usuarios = {u['id']: u for u in usuarios}

            cursor.execute('SELECT codigo, nombre, precio, stock, vendedor_id, '
                           'tipo, meses_garantia, estado_conservacion FROM articulos')
            articulos = []
            for a in cursor.fetchall():
                fila = {'codigo': a['codigo'], 'nombre': a['nombre'],
                        'precio': a['precio'], 'stock': a['stock'],
                        'vendedor': a['vendedor_id'], 'tipo': a['tipo']}
                if a['tipo'] == 'Nuevo':
                    fila['meses_garantia'] = a['meses_garantia']
                else:
                    fila['estado_conservacion'] = a['estado_conservacion']
                articulos.append(fila)

            cursor.execute('SELECT usuario_id, articulo_codigo FROM favoritos')
            for f in cursor.fetchall():
                mapa_usuarios[f['usuario_id']]['favoritos'].append(f['articulo_codigo'])
            cursor.execute('SELECT usuario_id, articulo_codigo, cantidad, '
                           'precio_unitario FROM carrito_items')
            for i in cursor.fetchall():
                mapa_usuarios[i['usuario_id']]['carrito'].append({
                    'articulo': i['articulo_codigo'], 'cantidad': i['cantidad'],
                    'precio_unitario': i['precio_unitario'],
                })

            cursor.execute('SELECT id, comprador_id, estado_pago, estado_envio, '
                           'metodo_pago_tipo, metodo_pago_saldo FROM transacciones')
            transacciones = []
            for t in cursor.fetchall():
                metodo = None
                if t['metodo_pago_tipo'] is not None:
                    metodo = {'tipo': t['metodo_pago_tipo'],
                              'saldo': t['metodo_pago_saldo']}
                transacciones.append({'id': t['id'], 'comprador': t['comprador_id'],
                                      'estado_pago': t['estado_pago'],
                                      'estado_envio': t['estado_envio'],
                                      'metodo_pago': metodo, 'items': []})
            mapa_transacciones = {t['id']: t for t in transacciones}
            cursor.execute('SELECT transaccion_id, articulo_codigo, cantidad, '
                           'precio_unitario FROM transaccion_items')
            for i in cursor.fetchall():
                mapa_transacciones[i['transaccion_id']]['items'].append({
                    'articulo': i['articulo_codigo'], 'cantidad': i['cantidad'],
                    'precio_unitario': i['precio_unitario'],
                })

            return importar_datos({
                'version': cfg['version_formato'],
                'siguiente_transaccion': cfg['siguiente_transaccion'],
                'usuarios': usuarios, 'articulos': articulos,
                'transacciones': transacciones,
            })
        finally:
            cursor.close()
    finally:
        conexion.close()
