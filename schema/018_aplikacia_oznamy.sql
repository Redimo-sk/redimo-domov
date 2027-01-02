-- Redimo Domov - sprava o novom zariadeni a pouzite pozvanky (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 15-aplikacia po scheme 17, aj v dome, ktory ju uz ma.
SET NAMES utf8mb4;

-- `oznamit` 1 znamena, ze sprava o novom zariadeni este neodisla, `pozval` je tvorca pozvanky, ktory ju ma tiez dostat. Po
-- doruceni sa oba vynuluju. Zariadenia pridane pred touto zmenou spravu necakaju.
ALTER TABLE `aplikacia_zariadenia`
  ADD COLUMN IF NOT EXISTS `oznamit` tinyint(1) NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS `prijali` text DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `pozval` varchar(22) DEFAULT NULL;

-- Pouzita pozvanka je zaznam o tom, kto koho a kedy pozval. Sluzba aplikacie na nej uz nic nezmeni, ani koniec platnosti,
-- podla ktoreho krok maze stare pozvanky.
CREATE TRIGGER IF NOT EXISTS `aplikacia_pozvanky_pouzita` BEFORE UPDATE ON `aplikacia_pozvanky` FOR EACH ROW
  SET NEW.`do` = IF(OLD.`pouzita` IS NULL, NEW.`do`, OLD.`do`),
      NEW.`zrusena` = IF(OLD.`pouzita` IS NULL, NEW.`zrusena`, OLD.`zrusena`),
      NEW.`pouzita` = COALESCE(OLD.`pouzita`, NEW.`pouzita`);

-- Verzia az na konci: ked zmena tabulky neprejde, krok ju pri dalsom behu skusi znova.
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (18,'aplikacia - sprava o novom zariadeni, pouzita pozvanka sa nemeni');
