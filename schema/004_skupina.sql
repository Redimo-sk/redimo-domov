-- Redimo Domov - schema domacej skupiny (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Popis je v docs/SIET.md, kapitola Domaca skupina.
-- Vlastne udaje su v `skupina_vlastne`, kopie z inych domov len v `skupina_cudzie`: nikdy nie v jednej tabulke.
-- S verejnou sietou (`siet_*`) nema nic spolocne. Prazdna `osoba` znamena, ze udaj nie je o cloveku.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (4,'domaca skupina - listiny, vymena, straz a zalohy');

-- Tabulka `skupina_nastavenie`: ktora domacnost som a rozrobene veci; kluce su zasifrovane klucom z trezora
CREATE TABLE IF NOT EXISTS `skupina_nastavenie` (
  `meno` varchar(40) NOT NULL,
  `hodnota` longtext NOT NULL CHECK (json_valid(`hodnota`)),
  PRIMARY KEY (`meno`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_listiny`: retaz kazdej domacnosti (d_) a skupiny (s_), kazda zvlast
CREATE TABLE IF NOT EXISTS `skupina_listiny` (
  `retaz` varchar(22) NOT NULL,
  `poradie` int(10) unsigned NOT NULL,
  `id` char(64) NOT NULL,
  `listina` longtext NOT NULL CHECK (json_valid(`listina`)),
  PRIMARY KEY (`retaz`,`poradie`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_suhlasy`: listiny `moj_dom`, len medzi domami, ktorych sa tykaju
CREATE TABLE IF NOT EXISTS `skupina_suhlasy` (
  `id` char(64) NOT NULL,
  `listina` longtext NOT NULL CHECK (json_valid(`listina`)),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_domy`: sietovy kluc domu pre uzol, na ktorom bezi, a co o nom vie straz
CREATE TABLE IF NOT EXISTS `skupina_domy` (
  `dom` varchar(22) NOT NULL,
  `uzol` varchar(20) DEFAULT NULL,
  `kluc` char(43) DEFAULT NULL,
  `naposledy` char(20) DEFAULT NULL,
  `udrzba_do` char(20) DEFAULT NULL,
  `ohlasene` char(20) DEFAULT NULL,
  PRIMARY KEY (`dom`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_vlastne`: udaje tohto domu, posledna verzia; prazdne `telo` je zmazany zaznam
CREATE TABLE IF NOT EXISTS `skupina_vlastne` (
  `polozka` varchar(20) NOT NULL,
  `kluc` varchar(190) NOT NULL,
  `osoba` varchar(22) NOT NULL DEFAULT '',
  `cislo` bigint(20) unsigned NOT NULL,
  `kedy` char(20) NOT NULL,
  `zmenene` char(20) NOT NULL,
  `telo` longtext DEFAULT NULL CHECK (`telo` IS NULL OR json_valid(`telo`)),
  PRIMARY KEY (`polozka`,`kluc`,`osoba`),
  KEY `ix_cislo` (`cislo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_dorucene`: ktoru verziu nasho zaznamu iny dom potvrdil
CREATE TABLE IF NOT EXISTS `skupina_dorucene` (
  `dom` varchar(22) NOT NULL,
  `polozka` varchar(20) NOT NULL,
  `kluc` varchar(190) NOT NULL,
  `osoba` varchar(22) NOT NULL DEFAULT '',
  `cislo` bigint(20) unsigned NOT NULL,
  PRIMARY KEY (`dom`,`polozka`,`kluc`,`osoba`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_cudzie`: kopie z inych domov, len na citanie; `nove` je poplach, o ktorom dom este nepovedal
CREATE TABLE IF NOT EXISTS `skupina_cudzie` (
  `dom` varchar(22) NOT NULL,
  `polozka` varchar(20) NOT NULL,
  `kluc` varchar(190) NOT NULL,
  `osoba` varchar(22) NOT NULL DEFAULT '',
  `cislo` bigint(20) unsigned NOT NULL,
  `kedy` char(20) NOT NULL,
  `prijate` char(20) NOT NULL,
  `nove` tinyint(1) NOT NULL DEFAULT 0,
  `telo` longtext DEFAULT NULL CHECK (`telo` IS NULL OR json_valid(`telo`)),
  PRIMARY KEY (`dom`,`polozka`,`kluc`,`osoba`),
  KEY `ix_nove` (`nove`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_oznamy`: spravy ludom; `zdroj` je dom, ktory nas poziadal o dorucenie, prazdny je vlastna
CREATE TABLE IF NOT EXISTS `skupina_oznamy` (
  `zdroj` varchar(22) NOT NULL DEFAULT '',
  `id` char(32) NOT NULL,
  `osoby` text DEFAULT NULL CHECK (`osoby` IS NULL OR json_valid(`osoby`)),
  `text` text NOT NULL,
  `naliehave` tinyint(1) NOT NULL DEFAULT 0,
  `kedy` char(20) NOT NULL,
  `plati_do` char(20) NOT NULL,
  `stav` enum('novy','doruceny','nejde') NOT NULL DEFAULT 'novy',
  `u` varchar(22) DEFAULT NULL,
  `u_od` char(20) DEFAULT NULL,
  `skusene` text NOT NULL CHECK (json_valid(`skusene`)),
  `oznamene` tinyint(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`zdroj`,`id`),
  KEY `ix_stav` (`stav`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_povely`: povely do ineho domu (`von`) a z ineho domu (`dnu`), kazde id sa vykona najviac raz
CREATE TABLE IF NOT EXISTS `skupina_povely` (
  `smer` enum('von','dnu') NOT NULL,
  `id` char(32) NOT NULL,
  `dom` varchar(22) NOT NULL,
  `povel` text NOT NULL CHECK (json_valid(`povel`)),
  `kedy` char(20) NOT NULL,
  `plati_do` char(20) NOT NULL,
  `stav` enum('caka','odoslany','telefon','vykonava','vykonany','odmietnuty','neuspel','vyprsal') NOT NULL DEFAULT 'caka',
  `odpoved` varchar(400) NOT NULL DEFAULT '',
  `potvrdil` varchar(22) DEFAULT NULL,
  `oznamene` tinyint(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`smer`,`id`),
  KEY `ix_stav` (`stav`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_podpisy`: podpis z telefonu k citlivemu povelu do ineho domu, kym ho cielovy dom nedostane
CREATE TABLE IF NOT EXISTS `skupina_podpisy` (
  `id` char(32) NOT NULL,
  `podpis` text NOT NULL CHECK (json_valid(`podpis`)),
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_ziadosti`: listiny, ktore cakaju na potvrdenie spravcu v telefone
CREATE TABLE IF NOT EXISTS `skupina_ziadosti` (
  `id` char(32) NOT NULL,
  `druh` varchar(20) NOT NULL,
  `polia` text NOT NULL CHECK (json_valid(`polia`)),
  `popis` text NOT NULL,
  `plati_do` char(20) NOT NULL,
  `zaznam` text DEFAULT NULL CHECK (`zaznam` IS NULL OR json_valid(`zaznam`)),
  `predosla` char(64) DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_zalohy`: zasifrovana zaloha domu `dom`, ktoru drzi dom `u`; `hotovo` je pocet odovzdanych kuskov
CREATE TABLE IF NOT EXISTS `skupina_zalohy` (
  `dom` varchar(22) NOT NULL,
  `u` varchar(22) NOT NULL,
  `zaloha` char(64) NOT NULL,
  `kedy` char(20) NOT NULL,
  `kuskov` int(10) unsigned NOT NULL,
  `hotovo` int(10) unsigned NOT NULL DEFAULT 0,
  `stav` enum('prichadza','cela') NOT NULL DEFAULT 'prichadza',
  `overena` char(20) DEFAULT NULL,
  PRIMARY KEY (`dom`,`u`,`zaloha`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `skupina_kusky`: kusky zaloh; bez kluca domu, ktoremu patria, sa precitat nedaju
CREATE TABLE IF NOT EXISTS `skupina_kusky` (
  `zaloha` char(64) NOT NULL,
  `poradie` int(10) unsigned NOT NULL,
  `odtlacok` char(64) NOT NULL,
  `obsah` mediumblob NOT NULL,
  PRIMARY KEY (`zaloha`,`poradie`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
