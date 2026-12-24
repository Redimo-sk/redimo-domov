-- Redimo Domov - schema siete domacnosti (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Popis je v docs/SIET.md.
-- Vymaz jednym prechodom: vsetko, co patri uzlu, ma stlpec `uzol`, a co ho v cudzom tele spomina,
-- je v siet_odkazy. Nova tabulka s udajom o uzle musi mat `uzol` a patri do TABULKY_UZLA v sklad.py.
-- Lehoty tu nie su: ratali by sa zo starych hodnot. Pocitaju sa z druhu a cisla uzavierky.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (3,'siet - denniky uzlov, preukazy a uzavierky');

-- Tabulka `siet_uzavierky`: uznane uzavierky, ostavaju natrvalo; `id` je odtlacok bez podpisov
CREATE TABLE IF NOT EXISTS `siet_uzavierky` (
  `cislo` bigint(20) unsigned NOT NULL,
  `id` char(64) NOT NULL,
  `den` char(10) NOT NULL,
  `vydal` enum('centrala','rada') NOT NULL,
  `telo` longtext NOT NULL CHECK (json_valid(`telo`)),
  PRIMARY KEY (`cislo`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_poverenia`: pracovne kluce centraly podpisane jej hlavnym klucom
CREATE TABLE IF NOT EXISTS `siet_poverenia` (
  `seria` int(10) unsigned NOT NULL,
  `poverenie` longtext NOT NULL CHECK (json_valid(`poverenie`)),
  PRIMARY KEY (`seria`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_preukazy`: vsetky serie, stare overuju historiu; `kid` je odtlacok podpisoveho kluca
CREATE TABLE IF NOT EXISTS `siet_preukazy` (
  `uzol` varchar(20) NOT NULL,
  `seria` int(10) unsigned NOT NULL,
  `id` char(64) NOT NULL,
  `od_uzavierky` bigint(20) unsigned NOT NULL,
  `vydal` enum('centrala','rada') NOT NULL,
  `kid` char(43) NOT NULL,
  `znacka` char(64) NOT NULL,
  `preukaz` longtext NOT NULL CHECK (json_valid(`preukaz`)),
  PRIMARY KEY (`uzol`,`seria`),
  KEY `ix_znacka` (`znacka`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_zrusenia`: zrusene serie preukazov, pri viacerych plati najstarsia uzavierka
CREATE TABLE IF NOT EXISTS `siet_zrusenia` (
  `uzol` varchar(20) NOT NULL,
  `seria` int(10) unsigned NOT NULL,
  `od_uzavierky` bigint(20) unsigned NOT NULL,
  `pokyn` longtext NOT NULL CHECK (json_valid(`pokyn`)),
  PRIMARY KEY (`uzol`,`seria`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_zapisy`: hlavicky vsetkych dennikov. Dva riadky s rovnakym uzlom a cislom su
-- rozdvojeny dennik. `caka` este nema predosly zapis alebo uzavierku, nic neovplyvnuje.
CREATE TABLE IF NOT EXISTS `siet_zapisy` (
  `id` char(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  `cislo` bigint(20) unsigned NOT NULL,
  `predosly` char(64) DEFAULT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `druh` varchar(20) NOT NULL,
  `kid` char(43) NOT NULL,
  `seria` int(10) unsigned NOT NULL DEFAULT 0,
  `stav` enum('caka','platny') NOT NULL DEFAULT 'caka',
  `telo_stav` enum('chyba','mam','zmazane','nad_limit','odmietnute','uplynute') NOT NULL DEFAULT 'chyba',
  `telo_bajtov` int(10) unsigned NOT NULL,
  `hlavicka` text NOT NULL CHECK (json_valid(`hlavicka`)),
  PRIMARY KEY (`id`),
  KEY `ix_uzol` (`uzol`,`cislo`),
  KEY `ix_predosly` (`predosly`),
  KEY `ix_druh` (`druh`,`uzavierka`),
  KEY `ix_stav` (`stav`,`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_tela`: tela zapisov zvlast, aby sa dali zmazat a hlavicka ostala; `uzol` je autor
CREATE TABLE IF NOT EXISTS `siet_tela` (
  `id` char(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  `telo` longtext NOT NULL CHECK (json_valid(`telo`)),
  PRIMARY KEY (`id`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_odkazy`: na co telo ukazuje: spomenuty uzol, tema, odpoved, vymaz, balik.
-- `tema` a `odpoved` ostanu aj po vymaze jedneho tela, su to len odtlacky. Po odchode uzla nie.
CREATE TABLE IF NOT EXISTS `siet_odkazy` (
  `id` char(64) NOT NULL,
  `druh` enum('uzol','tema','odpoved','vymaz','balik') NOT NULL,
  `hodnota` varchar(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  PRIMARY KEY (`id`,`druh`,`hodnota`),
  KEY `ix_hodnota` (`druh`,`hodnota`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_baliky`: baliky rieseni podla odtlacku, bez autora
CREATE TABLE IF NOT EXISTS `siet_baliky` (
  `odtlacok` char(64) NOT NULL,
  `obsah` mediumblob NOT NULL,
  PRIMARY KEY (`odtlacok`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_listy`: listy stromov poslednych uzavierok; po odchode uzla ostane len odtlacok
CREATE TABLE IF NOT EXISTS `siet_listy` (
  `uzavierka` bigint(20) unsigned NOT NULL,
  `odtlacok` char(64) NOT NULL,
  `uzol` varchar(20) DEFAULT NULL,
  `cislo` bigint(20) unsigned DEFAULT NULL,
  `id` char(64) DEFAULT NULL,
  `sol` char(22) DEFAULT NULL,
  PRIMARY KEY (`uzavierka`,`odtlacok`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_znacky`: uzly, ktore odisli; `pokyn` je doklad a po lehote sa vyprazdni
CREATE TABLE IF NOT EXISTS `siet_znacky` (
  `znacka` char(64) NOT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `pokyn` text DEFAULT NULL CHECK (`pokyn` IS NULL OR json_valid(`pokyn`)),
  PRIMARY KEY (`znacka`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_tepy`: posledny tep uzla
CREATE TABLE IF NOT EXISTS `siet_tepy` (
  `uzol` varchar(20) NOT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `cas` char(20) NOT NULL,
  `tep` text NOT NULL CHECK (json_valid(`tep`)),
  PRIMARY KEY (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_potvrdenky`: "mam" od inych uzlov; `predmet` je kod uzla alebo odtlacok balika
CREATE TABLE IF NOT EXISTS `siet_potvrdenky` (
  `uzol` varchar(20) NOT NULL,
  `predmet` varchar(64) NOT NULL,
  `cislo` bigint(20) unsigned NOT NULL,
  `id` char(64) DEFAULT NULL,
  `potvrdenka` text NOT NULL CHECK (json_valid(`potvrdenka`)),
  PRIMARY KEY (`uzol`,`predmet`),
  KEY `ix_predmet` (`predmet`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
