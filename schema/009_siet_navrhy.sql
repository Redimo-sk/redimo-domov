-- Redimo Domov - co chce dom povedat sieti domacnosti (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Popis je v docs/SIET.md, kapitola Zapis domu.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (9,'siet - co odide: navrhy zapisov, ktore cakaju na cloveka alebo na podpis');

-- Tabulka `siet_navrhy`: o com clovek rozhoduje a ako to dopadlo. Riadok ostava, aby sa cislo nikdy nezopakovalo. Sluzba siete v nej
-- smie menit len stav a zaznam o odoslani.
CREATE TABLE IF NOT EXISTS `siet_navrhy` (
  `cislo` int(11) NOT NULL,
  `druh` varchar(20) NOT NULL,
  `stav` enum('caka','schvaleny','odoslany','zahodeny','dovera2') NOT NULL DEFAULT 'caka',
  `kedy` char(20) NOT NULL,
  `zapis` char(64) DEFAULT NULL,
  `prekazka` varchar(400) NOT NULL DEFAULT '',
  PRIMARY KEY (`cislo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_navrhy_obsah`: presne znenie a balik. Zapisuje ho len spravca, sluzba siete ho smie precitat a po odoslani zmazat.
CREATE TABLE IF NOT EXISTS `siet_navrhy_obsah` (
  `cislo` int(11) NOT NULL,
  `telo` longtext NOT NULL CHECK (json_valid(`telo`)),
  `balik` longblob DEFAULT NULL,
  PRIMARY KEY (`cislo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
