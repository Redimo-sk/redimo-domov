-- Druh potvrdí správca pri pozvaní. Staré zariadenie bez potvrdenia nesmie hlásiť prítomnosť.
ALTER TABLE `aplikacia_pozvanky` ADD COLUMN IF NOT EXISTS `telefon` tinyint NOT NULL DEFAULT 0;
ALTER TABLE `aplikacia_zariadenia`
  ADD COLUMN IF NOT EXISTS `telefon` tinyint NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS `pin_pokusy` varchar(500) DEFAULT NULL;
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (16,'aplikácia - telefón a denný limit PIN');
