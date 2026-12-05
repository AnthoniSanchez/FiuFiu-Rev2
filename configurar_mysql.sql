CREATE DATABASE IF NOT EXISTS fiufiu
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

CREATE USER IF NOT EXISTS 'fiufiu_app'@'localhost'
  IDENTIFIED BY 'CAMBIA_ESTA_CLAVE';
GRANT SELECT, INSERT, UPDATE, DELETE, CREATE
  ON fiufiu.* TO 'fiufiu_app'@'localhost';

-- La aplicación crea las tablas cuando se abre por primera vez.
-- Si el usuario ya existía, CREATE USER IF NOT EXISTS no cambia su clave:

