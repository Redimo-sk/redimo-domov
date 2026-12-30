-- Nová hodnota je až za všetkými pôvodnými. Nečíslovať existujúce stavy nanovo.
-- Pri inej schéme neodstraňovať cudzie hodnoty, prerušiť pred ALTER.
SET NAMES utf8mb4;
DELIMITER //
BEGIN NOT ATOMIC
  DECLARE t TEXT;
  SELECT COLUMN_TYPE INTO t FROM information_schema.COLUMNS
    WHERE TABLE_SCHEMA=DATABASE() AND TABLE_NAME='siet_navrhy' AND COLUMN_NAME='stav';
  IF t = 'enum(''caka'',''schvaleny'',''odoslany'',''zahodeny'')' THEN
    ALTER TABLE siet_navrhy MODIFY COLUMN stav enum('caka','schvaleny','odoslany','zahodeny','dovera2') NOT NULL DEFAULT 'caka';
  ELSEIF t IS NULL OR t <> 'enum(''caka'',''schvaleny'',''odoslany'',''zahodeny'',''dovera2'')' THEN
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT='Neznama verzia siet_navrhy.stav';
  END IF;
END//
DELIMITER ;
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (14,'siet - oddelene cakanie dovera v2');
