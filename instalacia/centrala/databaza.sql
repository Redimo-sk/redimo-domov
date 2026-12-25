-- Centrála siete domácností: databázy a práva jej služieb (docs/CENTRALA.md). V domácnosti sa nikdy nenasadí.
-- Správca ho spustí na stroji centrály, aj opakovane: mariadb < /opt/redimo-centrala/instalacia/centrala/databaza.sql
-- V `kardea` sú tabuľky siete rovnaké ako v každom dome a píše do nej aj služba pre uzly, ktorá je na internete. Databázu
-- `centrala` vidí len vedenie. Prihlásiť sa vie iba používateľ stroja s rovnakým menom.
SET NAMES utf8mb4;
CREATE DATABASE IF NOT EXISTS `kardea` CHARACTER SET utf8mb4;
CREATE DATABASE IF NOT EXISTS `centrala` CHARACTER SET utf8mb4;

USE `kardea`;
CREATE TABLE IF NOT EXISTS `rd_schema` (
  `verzia` int(11) NOT NULL,
  `popis` varchar(255) NOT NULL DEFAULT '',
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`verzia`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
SOURCE /opt/redimo-centrala/schema/003_siet.sql

-- Tabuľka `centrala_schranka`: odkazy medzi vedením a službou pre uzly: výzva po spustení, odpovede uzlov, týždenné kľúče členov
-- rady. Čo si z nej vedenie vezme, znova overí.
CREATE TABLE IF NOT EXISTS `centrala_schranka` (
  `druh` varchar(20) NOT NULL,
  `kluc` varchar(80) NOT NULL,
  `uzol` varchar(20) NOT NULL DEFAULT '',
  `den` char(10) NOT NULL DEFAULT '',
  `udaj` longtext NOT NULL CHECK (json_valid(`udaj`)),
  PRIMARY KEY (`druh`,`kluc`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

USE `centrala`;

-- Tabuľka `udaje`: čo si vedenie pamätá medzi behmi. Riadok o uzle má jeho kód v stĺpci `uzol` a zmizne s ním.
CREATE TABLE IF NOT EXISTS `udaje` (
  `druh` varchar(20) NOT NULL,
  `kluc` varchar(80) NOT NULL,
  `uzol` varchar(20) NOT NULL DEFAULT '',
  `den` char(10) NOT NULL DEFAULT '',
  `udaj` longtext NOT NULL CHECK (json_valid(`udaj`)),
  PRIMARY KEY (`druh`,`kluc`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabuľka `poziadavky`: každá zmena z portálu raz. `kto` je rola a náhodné číslo človeka, meno sem nepríde. Odpoveď sa po
-- 30 dňoch zmaže.
CREATE TABLE IF NOT EXISTS `poziadavky` (
  `kluc` varchar(64) NOT NULL,
  `odtlacok` char(64) NOT NULL,
  `kto` varchar(80) NOT NULL,
  `den` char(10) NOT NULL,
  `odpoved` longtext DEFAULT NULL CHECK (`odpoved` IS NULL OR json_valid(`odpoved`)),
  PRIMARY KEY (`kluc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE USER IF NOT EXISTS 'redimo-centrala'@'localhost' IDENTIFIED VIA unix_socket;
CREATE USER IF NOT EXISTS 'redimo-centrala-uzly'@'localhost' IDENTIFIED VIA unix_socket;
GRANT SELECT, INSERT, UPDATE, DELETE ON `kardea`.* TO 'redimo-centrala'@'localhost', 'redimo-centrala-uzly'@'localhost';
GRANT SELECT, INSERT, UPDATE, DELETE ON `centrala`.* TO 'redimo-centrala'@'localhost';
