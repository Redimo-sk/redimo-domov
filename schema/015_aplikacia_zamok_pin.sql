-- Redimo Domov - zamok aplikacie v telefone a PIN na spolocnom tablete (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 15-aplikacia po scheme 7 a skor nez novy program sluzby,
-- aj v dome, ktory uz bezi.
SET NAMES utf8mb4;

-- `zamok` je verejny kluc P-256 (SPKI v base64url), ktory telefon pouzije len po overeni cloveka. Prazdny znamena bez zamku:
-- zariadenia pridane pred touto zmenou a spolocny tablet ho nemaju a funguju ako doteraz. Odomknutie je len v pamati sluzby.
-- `pin` je pri telefone, v ktorom si ho dospely clen nastavil: nahodna sol a odtlacok scrypt v sestnastkovej sustave, oddelene
-- znakom $. Samotny PIN sa nikde neuklada. Odhlasenim telefonu PIN zanikne. Prazdny znamena bez PIN-u.
-- `pin_chyby`, `pin_zamknute`, `pin_komu` a `pin_oznam` su pri spolocnom tablete: pokusy od posledneho spravneho PIN-u, do kedy
-- je zadavanie zamknute, cisla ludi s PIN-om, za ktorych niekto skusal, a komu o tom sprava este neodisla. Plati aj po restarte.
ALTER TABLE `aplikacia_zariadenia`
  ADD COLUMN IF NOT EXISTS `zamok` varchar(200) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `pin` varchar(120) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `pin_chyby` smallint(5) NOT NULL DEFAULT 0,
  ADD COLUMN IF NOT EXISTS `pin_zamknute` char(20) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `pin_komu` varchar(1000) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `pin_oznam` varchar(1000) DEFAULT NULL;

-- Verzia az na konci: ked zmena tabulky neprejde, krok ju pri dalsom behu skusi znova.
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (15,'aplikacia - zamok aplikacie a PIN na spolocnom tablete');
