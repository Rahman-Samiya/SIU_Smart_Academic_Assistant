-- Creates an empty SIU Smart Academic Assistant database (Bangla-safe charset).
-- Run in phpMyAdmin (SQL tab) or: mysql -u root < database/create_database.sql
-- Then create the tables with `alembic upgrade head`, or import database/schema.sql instead.

CREATE DATABASE IF NOT EXISTS `siu_assistant`
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;
