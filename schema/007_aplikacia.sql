-- Redimo Domov - schema servera aplikacie (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 15-aplikacia, tabulky zo schem 004 a 006 uz musia byt.
-- Vyzvy a prihlasenia su len v pamati sluzby, po jej restarte sa zariadenie prihlasi samo svojim klucom.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (7,'aplikacia - telefony a tablety a pohlady len na clenov tohto domu');

-- Tabulka `aplikacia_zariadenia`: verejny kluc kazdeho zariadenia. Riadok ostane aj po odhlaseni, ten isty kluc sa uz nevrati.
-- Prazdna `osoba` je spolocny tablet, `verzia` je cislo obalu, ktorym sa zariadenie naposledy ozvalo.
CREATE TABLE IF NOT EXISTS `aplikacia_zariadenia` (
  `id` varchar(10) NOT NULL,
  `osoba` varchar(22) DEFAULT NULL,
  `nazov` varchar(60) NOT NULL,
  `kluc` varchar(200) NOT NULL,
  `verzia` int(10) unsigned NOT NULL DEFAULT 0,
  `pridane` char(20) NOT NULL,
  `naposledy` char(20) NOT NULL,
  `odhlasene` char(20) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE (`kluc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `aplikacia_pozvanky`: len odtlacok kodu z QR, plati raz a 15 minut. Prazdna `osoba` je spolocny tablet.
CREATE TABLE IF NOT EXISTS `aplikacia_pozvanky` (
  `odtlacok` char(64) NOT NULL,
  `osoba` varchar(22) DEFAULT NULL,
  `do` char(20) NOT NULL,
  `pouzita` char(20) DEFAULT NULL,
  PRIMARY KEY (`odtlacok`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Sluzba aplikacie nevidi kluce domacej skupiny, listiny inych domov ani ucty: dostane len tieto dva pohlady.
CREATE VIEW IF NOT EXISTS `aplikacia_listiny` AS
  SELECT l.`poradie`, l.`id`, l.`listina` FROM `skupina_listiny` l
  JOIN `skupina_nastavenie` n ON n.`meno`='dom' AND n.`hodnota`=CONCAT('"',l.`retaz`,'"');

CREATE VIEW IF NOT EXISTS `aplikacia_ludia` AS
  SELECT `osoba`, `profil`, `meno` FROM `clenovia_ucty`;
