-- Redimo Domov - pozvanky do aplikacie vydane priamo v aplikacii (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 15-aplikacia po scheme 7, aj v dome, ktory uz bezi:
-- doterajsie pozvanky ostanu, len nemaju tvorcu.
SET NAMES utf8mb4;

-- `tvorca` je clen, ktory pozvanku vydal v aplikacii, prazdny pri pozvanke z terminalu spravcu. `vydana` sluzi na strop
-- vydanych pozvanok za hodinu, `zrusena` je cas, ked ju niekto zrusil alebo vymenil za novu. Kod z aplikacie plati raz a 10 minut.
ALTER TABLE `aplikacia_pozvanky`
  ADD COLUMN IF NOT EXISTS `tvorca` varchar(22) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `vydana` char(20) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `zrusena` char(20) DEFAULT NULL,
  ADD INDEX IF NOT EXISTS `tvorca` (`tvorca`, `vydana`);

-- Verzia az na konci: ked zmena tabulky neprejde, krok ju pri dalsom behu skusi znova.
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (17,'aplikacia - kto pozvanku vydal a kedy ju zrusil');
