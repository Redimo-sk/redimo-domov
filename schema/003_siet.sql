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
-- rozdvojeny dennik. `caka` este nema predosly zapis alebo uzavierku, nic neovplyvnuje. `cudzi` je zapis
-- uzla z ineho useku, ktory sa tyka uzla v tom nasom; `zaradeny` je uzavierka, v ktorej suhrne uz je.
CREATE TABLE IF NOT EXISTS `siet_zapisy` (
  `id` char(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  `cislo` bigint(20) unsigned NOT NULL,
  `predosly` char(64) DEFAULT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `druh` varchar(20) NOT NULL,
  `kid` char(43) NOT NULL,
  `seria` int(10) unsigned NOT NULL DEFAULT 0,
  `stav` enum('caka','platny','cudzi') NOT NULL DEFAULT 'caka',
  `telo_stav` enum('chyba','mam','zmazane','nad_limit','odmietnute','uplynute') NOT NULL DEFAULT 'chyba',
  `telo_bajtov` int(10) unsigned NOT NULL,
  `hlavicka` text NOT NULL CHECK (json_valid(`hlavicka`)),
  `zaradeny` bigint(20) unsigned NOT NULL DEFAULT 0,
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
-- `ciel` je uzol, ktoreho sa zapis ineho uzla tyka; zapisuje sa, len ked ma siet viac usekov. Kym to, na co zapis ukazuje,
-- neprislo, je tu namiesto neho `vec`: id alebo odtlacok balika.
CREATE TABLE IF NOT EXISTS `siet_odkazy` (
  `id` char(64) NOT NULL,
  `druh` enum('uzol','tema','odpoved','vymaz','balik','ciel','vec') NOT NULL,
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

-- Kym ma siet jediny usek, su `siet_suhrny` a `siet_vahy` prazdne a v `siet_zoznamy` ma tabulku hodnotenia len ten, kto ju pocita.
-- Katalog ma kazdy vzdy.

-- Tabulka `siet_suhrny`: denne suhrny usekov. `cesta` je dokaz, ze suhrn je v uzavierke, bez nej je to navrh
CREATE TABLE IF NOT EXISTS `siet_suhrny` (
  `id` char(64) NOT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `usek` int(10) unsigned NOT NULL,
  `suhrn` text NOT NULL CHECK (json_valid(`suhrn`)),
  `podpisy` text NOT NULL CHECK (json_valid(`podpisy`)),
  `cesta` text DEFAULT NULL CHECK (`cesta` IS NULL OR json_valid(`cesta`)),
  PRIMARY KEY (`id`),
  KEY `ix_uzavierka` (`uzavierka`,`usek`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_zoznamy`: z coho je suhrn spocitany; po odidenom uzle ostane v strome len odtlacok listu
CREATE TABLE IF NOT EXISTS `siet_zoznamy` (
  `id` char(64) NOT NULL,
  `strom` enum('zapisy','bez_textu','hodnotenia','hlasy','cudzie','tabulka','vybor','katalog','namietky','trapenia') NOT NULL,
  `zoznam` longtext NOT NULL CHECK (json_valid(`zoznam`)),
  PRIMARY KEY (`id`,`strom`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_vahy`: hodnotenie uzla z ineho useku s dokazom z konecneho suhrnu
CREATE TABLE IF NOT EXISTS `siet_vahy` (
  `uzol` varchar(20) NOT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `udaj` text NOT NULL CHECK (json_valid(`udaj`)),
  `dokaz` text NOT NULL CHECK (json_valid(`dokaz`)),
  PRIMARY KEY (`uzol`,`uzavierka`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_katalogy`: co ma v katalogu ktory usek, podla jeho konecneho suhrnu; plati najnovsi
CREATE TABLE IF NOT EXISTS `siet_katalogy` (
  `usek` int(10) unsigned NOT NULL,
  `bity` tinyint(3) unsigned NOT NULL,
  `uzavierka` bigint(20) unsigned NOT NULL,
  `suhrn` text DEFAULT NULL CHECK (`suhrn` IS NULL OR json_valid(`suhrn`)),
  `cesta` text DEFAULT NULL CHECK (`cesta` IS NULL OR json_valid(`cesta`)),
  `zoznam` longtext NOT NULL CHECK (json_valid(`zoznam`)),
  PRIMARY KEY (`usek`,`bity`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_katalog`: polozky katalogu, hlada sa v nich len doma; `znacka` je autorova, podla nej zmiznu s nim
CREATE TABLE IF NOT EXISTS `siet_katalog` (
  `id` char(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  `znacka` char(64) NOT NULL,
  `miesto` int(10) unsigned NOT NULL,
  `stav` enum('prijate','odporucane') NOT NULL,
  `balik` char(64) DEFAULT NULL,
  `hlavicka` text NOT NULL CHECK (json_valid(`hlavicka`)),
  `telo` text NOT NULL CHECK (json_valid(`telo`)),
  PRIMARY KEY (`id`),
  KEY `ix_uzol` (`uzol`),
  KEY `ix_znacka` (`znacka`),
  KEY `ix_balik` (`balik`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_rada`: schranka rady. Co si jej clenovia odovzdavaju, kym centrala mlci, a co si o nej pamata tento dom.
-- Riadok, ktory nieco hovori o uzle, ma jeho kod v stlpci `uzol`, aby zmizol s nim.
CREATE TABLE IF NOT EXISTS `siet_rada` (
  `druh` varchar(20) NOT NULL,
  `kluc` varchar(80) NOT NULL,
  `uzol` varchar(20) NOT NULL DEFAULT '',
  `den` char(10) NOT NULL DEFAULT '',
  `udaj` longtext NOT NULL CHECK (json_valid(`udaj`)),
  PRIMARY KEY (`druh`,`kluc`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `siet_skusenosti`: ako v dome dopadlo, co prislo od ineho uzla; `vec` je id jeho zapisu, `uzol` autor. Nikam neodchadza,
-- zapisuje ju len spravca domu a rata sa z nej vlastne hodnotenie (dovera.py).
CREATE TABLE IF NOT EXISTS `siet_skusenosti` (
  `vec` char(64) NOT NULL,
  `uzol` varchar(20) NOT NULL,
  `stav` enum('nasadene','pomohlo','vratene','skodlive') NOT NULL,
  `den` char(10) NOT NULL,
  PRIMARY KEY (`vec`),
  KEY `ix_uzol` (`uzol`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
