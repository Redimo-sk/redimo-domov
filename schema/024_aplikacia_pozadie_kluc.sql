-- Kľúč behu na pozadí patrí jednému pridanému telefónu. Je tu len jeho odtlačok, s odhlásením telefónu prestane platiť.
-- Starý výpis číta zariadenia cez SELECT *, odtlačok má čítať len program, ktorý si ho výslovne vypýta.
ALTER TABLE `aplikacia_zariadenia` ADD COLUMN IF NOT EXISTS `pozadie` char(64) DEFAULT NULL;
ALTER TABLE aplikacia_zariadenia MODIFY COLUMN IF EXISTS pozadie char(64) INVISIBLE DEFAULT NULL;
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (24,'aplikácia - kľúč behu na pozadí');
