-- Redimo Domov - schema kanala medzi domacnostou a Redimo ID (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Vsetky casy zapisuje klient v UTC.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (2,'kanal - miestny rad sprav medzi domacnostou a Redimo ID');

-- Tabulka `kanal_vlakna`: vlakna domacnosti; `id` prideli Redimo ID pri zalozeni
CREATE TABLE IF NOT EXISTS `kanal_vlakna` (
  `slug` varchar(64) NOT NULL,
  `id` char(36) DEFAULT NULL,
  `predmet` varchar(40) NOT NULL,
  `druh` varchar(20) NOT NULL,
  `zalozene` datetime DEFAULT NULL,
  PRIMARY KEY (`slug`),
  KEY `ix_id` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_odchadzajuce`: navrhy a odoslane spravy. `id` je id spravy aj jej obalky a nemeni sa.
-- `vlakno` je slug z kanal_vlakna, pri odpovedi na ping priamo uuid vlakna od Redima.
-- Odoslane spravy sa nemazu skor nez 35 dni po odoslani: po obnove Redima zo zalohy sa posielaju znova.
-- Vtedy maju znova stav `odosiela` a prazdne `odoslane`. `caka_od`: odkedy chyba sprava, na ktoru odpovedaju.
CREATE TABLE IF NOT EXISTS `kanal_odchadzajuce` (
  `id` char(36) NOT NULL,
  `akcia` varchar(40) NOT NULL,
  `telo` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`telo`)),
  `telo_sha256` char(64) NOT NULL,
  `vlakno` varchar(64) NOT NULL,
  `odpoved_na` char(36) DEFAULT NULL,
  `stav` enum('navrh','schvalena','odosiela','odoslana','odmietnuta') NOT NULL DEFAULT 'navrh',
  `schvalene_sha256` char(64) DEFAULT NULL,
  `schvalil` varchar(80) DEFAULT NULL,
  `schvalene` datetime DEFAULT NULL,
  `seq` bigint(20) unsigned DEFAULT NULL,
  `obalka` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (`obalka` IS NULL OR json_valid(`obalka`)),
  `chyba` varchar(120) DEFAULT NULL,
  `vlakno_vymenene` tinyint(1) NOT NULL DEFAULT 0,
  `caka_od` datetime DEFAULT NULL,
  `vytvorene` datetime NOT NULL,
  `odoslane` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_seq` (`seq`),
  KEY `ix_stav` (`stav`,`vytvorene`),
  KEY `ix_odoslane` (`odoslane`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_prijate`: prijate spravy od Redima; `ulozena` caka na svoje poradie
-- `obsah_sha256` je odtlacok from, to, type, reply_to a body_sha256. Ked znama sprava pride s inym cislom,
-- to cislo dostane vlastny riadok s id `cislo-<seq>` bez obsahu, aby po nom neostala medzera.
CREATE TABLE IF NOT EXISTS `kanal_prijate` (
  `id` char(36) NOT NULL,
  `seq` bigint(20) unsigned NOT NULL,
  `akcia` varchar(40) NOT NULL,
  `telo` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`telo`)),
  `vlakno` char(36) NOT NULL,
  `odpoved_na` char(36) DEFAULT NULL,
  `stav` enum('ulozena','spracovana','odmietnuta') NOT NULL DEFAULT 'ulozena',
  `dovod` varchar(20) DEFAULT NULL,
  `obsah_sha256` char(64) NOT NULL,
  `prijate` datetime NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_seq` (`seq`),
  KEY `ix_prijate` (`prijate`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_prud`: cislovanie oboch smerov, zastaveny rad a zaciatok medzery
-- `zosuladit_do`: po obnove Redima posledne cislo, ktore treba poslat znova; NULL = netreba nic
-- `kluc_redima`: kid, ktorym bola podpisana posledna prijata sprava
CREATE TABLE IF NOT EXISTS `kanal_prud` (
  `projekt` varchar(64) NOT NULL,
  `dalsie_seq` bigint(20) unsigned NOT NULL DEFAULT 1,
  `posledne_prijate` bigint(20) unsigned NOT NULL DEFAULT 0,
  `zastavene` varchar(120) DEFAULT NULL,
  `medzera_od` datetime DEFAULT NULL,
  `zosuladit_do` bigint(20) unsigned DEFAULT NULL,
  `kluc_redima` varchar(64) DEFAULT NULL,
  PRIMARY KEY (`projekt`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_pokusy`: volania za posledny den, z nich sa pocitaju limity aj po restarte
CREATE TABLE IF NOT EXISTS `kanal_pokusy` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `druh` varchar(20) NOT NULL,
  `cas` datetime NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_druh` (`druh`,`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_upozornenia`: co uz clovek vie; zaznam zmizne, ked pricina pominie
CREATE TABLE IF NOT EXISTS `kanal_upozornenia` (
  `kluc` varchar(60) NOT NULL,
  `text` varchar(300) NOT NULL,
  PRIMARY KEY (`kluc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kanal_zneplatnene_kluce`: kluce Redima, ktore domacnost uz nikdy neprijme; riadky sa nemazu
CREATE TABLE IF NOT EXISTS `kanal_zneplatnene_kluce` (
  `kid` varchar(64) NOT NULL,
  `zistene` datetime NOT NULL,
  PRIMARY KEY (`kid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
