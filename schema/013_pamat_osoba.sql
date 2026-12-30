-- Redimo Domov - komu patri zapamatana veta a ci ma podklad na hladanie podla vyznamu (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Nasadi ju krok 07-pamat, plni ju sluzba pamate (kardea_pamat.py).
SET NAMES utf8mb4;

-- `osoba` je stale cislo clena z overeneho clenstva; prazdna je spolocna veta domacnosti, napriklad
-- z hlasovej jednotky. `vektor` je model, ktorym je veta spocitana v Qdrante, `vektor_kedy` posledny pokus o vypocet. V Qdrante
-- su len cisla a cislo vety, nikdy jej text.
ALTER TABLE `znalosti`
  ADD COLUMN IF NOT EXISTS `osoba` varchar(64) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `vektor` varchar(80) DEFAULT NULL,
  ADD COLUMN IF NOT EXISTS `vektor_kedy` datetime DEFAULT NULL,
  ADD INDEX IF NOT EXISTS `ix_osoba` (`osoba`);

-- Osobné vety sú mimo tabuľky, ktorú pozná starší program. Zdieľané ID sú signed INT.
-- Žiadna migrácia z nevydaných pracovných schém. Pri ich náleze inštaláciu zastaviť.
CREATE TABLE IF NOT EXISTS `znalosti_clenov` (
  `id` bigint unsigned NOT NULL AUTO_INCREMENT,
  `kluc` varchar(160) NOT NULL,
  `hodnota` text NOT NULL,
  `kategoria` varchar(60) DEFAULT NULL,
  `zdroj` varchar(80) DEFAULT NULL,
  `dolezitost` tinyint(4) DEFAULT 5,
  `platne_od` date DEFAULT NULL,
  `platne_do` date DEFAULT NULL,
  `updated_at` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `osoba` varchar(64) CHARACTER SET ascii COLLATE ascii_bin NOT NULL,
  `vektor` varchar(80) DEFAULT NULL,
  `vektor_kedy` datetime DEFAULT NULL,
  KEY `ix_osoba` (`osoba`),
  PRIMARY KEY (`id`),
  UNIQUE KEY `kluc` (`kluc`),
  KEY `ix_kat` (`kategoria`)
) ENGINE=InnoDB AUTO_INCREMENT=2147483648 DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Verzia az na konci: ked zmena tabulky neprejde, krok ju pri dalsom behu skusi znova.
INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (13,'pamat - komu patri veta, podklad na hladanie podla vyznamu');
