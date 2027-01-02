-- Zdieľanie polohy podľa aplikácie pre Android: značka obdobia súhlasu, presnosť bodu, odkedy je človek na mieste a kedy sa
-- telefón naposledy ozval. Stĺpce zo schémy 21 ostávajú, nový program ich nepotrebuje.
ALTER TABLE `aplikacia_poloha` ADD COLUMN IF NOT EXISTS `obdobie` varchar(32) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `presnost` int DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `od` bigint DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `naposledy` bigint DEFAULT NULL;
ALTER TABLE `aplikacia_trasa` ADD COLUMN IF NOT EXISTS `presnost` int NOT NULL DEFAULT 0;
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (25,'aplikácia - obdobie a presnosť polohy');
