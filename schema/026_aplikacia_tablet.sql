-- Redimo Domov - spolocny tablet: volba spravcu o zobudeni pohybom a kody na pripravu noveho tabletu (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 15-aplikacia po scheme 7.
SET NAMES utf8mb4;

-- `zobudenie` je posledna volba spravcu (1 zapnute), `zobudenie_zmena` jej poradie; 0 znamena, ze spravca este nevolil.
ALTER TABLE `aplikacia_zariadenia`
  ADD COLUMN IF NOT EXISTS `zobudenie` tinyint NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS `zobudenie_zmena` int NOT NULL DEFAULT 0;

-- Tabulka `aplikacia_priprava`: len odtlacok kodu z QR na pripravu tabletu. Plati raz a 2 hodiny, dovoli len stiahnut balik,
-- pristup k domu z neho nevznikne. Kod vydava spravca v terminali, sluzba ho len oznaci za pouzity.
CREATE TABLE IF NOT EXISTS `aplikacia_priprava` (
  `odtlacok` char(64) NOT NULL,
  `do` char(20) NOT NULL,
  `pouzita` char(20) DEFAULT NULL,
  PRIMARY KEY (`odtlacok`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Verzia az na konci: ked zmena tabulky neprejde, krok ju pri dalsom behu skusi znova.
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (26,'aplikacia - zobudenie tabletu a kod na jeho pripravu');
