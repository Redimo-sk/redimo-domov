-- Redimo Domov - schema clenov domacnosti (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Popis je v docs/CLENOVIA.md.
-- Prava su len v listinach (`skupina_listiny`). Tu je iba to, co listiny nemaju: meno k cislu, ucet v Home Assistante a telefony.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (6,'clenovia - prepojenie cisla osoby s menom, uctom a telefonmi');

-- Tabulka `clenovia_ucty`: riadok ostane aj po zruseni clenstva, inak by nikto nevedel, komu patri cislo v starych listinach
CREATE TABLE IF NOT EXISTS `clenovia_ucty` (
  `osoba` varchar(22) NOT NULL,
  `profil` varchar(24) DEFAULT NULL,
  `meno` varchar(80) NOT NULL,
  `ucet` varchar(64) DEFAULT NULL,
  `telefony` text NOT NULL CHECK (json_valid(`telefony`)),
  PRIMARY KEY (`osoba`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
