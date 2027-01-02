SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `aplikacia_odbery` (
  `osoba` varchar(22) NOT NULL,
  `telefon` varchar(10) NOT NULL,
  `odtlacok` char(64) NOT NULL,
  `posledne` bigint NOT NULL,
  `potvrdene` bigint NOT NULL,
  PRIMARY KEY (`osoba`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_spravy` (
  `osoba` varchar(22) NOT NULL,
  `cislo` bigint NOT NULL,
  `znacka` char(64) NOT NULL,
  `kedy` bigint NOT NULL,
  `obsah` text NOT NULL,
  `poziadavka` char(32),
  `ponuknuta` tinyint NOT NULL DEFAULT 0,
  `oznamena` tinyint NOT NULL DEFAULT 0,
  PRIMARY KEY (`osoba`, `cislo`),
  UNIQUE (`osoba`, `znacka`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_poloha` (
  `osoba` varchar(22) NOT NULL,
  `uloha` varchar(16) NOT NULL,
  `suhlas` char(64) NOT NULL,
  `zaciatok` bigint NOT NULL,
  `koniec` bigint NOT NULL,
  `uchovat` int NOT NULL,
  `telefon` varchar(10),
  `odtlacok` char(64),
  `kedy` bigint,
  `sirka` double,
  `dlzka` double,
  PRIMARY KEY (`osoba`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_divaci` (
  `osoba` varchar(22) NOT NULL,
  `divak` varchar(22) NOT NULL,
  PRIMARY KEY (`osoba`, `divak`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_trasa` (
  `osoba` varchar(22) NOT NULL,
  `kedy` bigint NOT NULL,
  `sirka` double NOT NULL,
  `dlzka` double NOT NULL,
  PRIMARY KEY (`osoba`, `kedy`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (21,'aplikácia - správy a poloha');
