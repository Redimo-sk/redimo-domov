-- Redimo Domov - schema nakladov na AI (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 08-hlas, plni ju straz hlasu (kardea_strazca.py).
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (8,'naklady - odhad nakladov na AI za den podla druhu prace');

-- Tabulka `naklady_ai`: odhad brany modelov v dolaroch. Bez textu rozhovorov a bez toho, kto sa pytal.
-- `bez_ceny` je pocet odpovedi, pri ktorych brana cenu modelu nepozna; skutocna suma je potom vyssia.
CREATE TABLE IF NOT EXISTS `naklady_ai` (
  `den` date NOT NULL,
  `druh` varchar(20) NOT NULL,
  `pocet` int(10) unsigned NOT NULL DEFAULT 0,
  `zlyhalo` int(10) unsigned NOT NULL DEFAULT 0,
  `bez_ceny` int(10) unsigned NOT NULL DEFAULT 0,
  `cena` decimal(12,6) NOT NULL DEFAULT 0,
  PRIMARY KEY (`den`,`druh`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
