-- Redimo Domov - zakladna schema databazy pre novu domacnost (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane.
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `rd_schema` (
  `verzia` int(11) NOT NULL,
  `popis` varchar(255) NOT NULL DEFAULT '',
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`verzia`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (1,'zakladna schema - prazdna databaza novej domacnosti');

-- Tabulka `autonomia_dennik`
CREATE TABLE IF NOT EXISTS `autonomia_dennik` (
  `meno` varchar(80) NOT NULL,
  `druh` varchar(16) NOT NULL,
  `den` date DEFAULT NULL,
  `zaciatok` datetime DEFAULT NULL,
  `koniec` datetime DEFAULT NULL,
  `stav` varchar(40) DEFAULT NULL,
  `rc` int(11) DEFAULT NULL,
  `head` varchar(64) DEFAULT NULL,
  `commity` longtext DEFAULT NULL,
  `subory` longtext DEFAULT NULL,
  `pocet_suborov` int(11) DEFAULT NULL,
  `v_mastri` tinyint(4) DEFAULT NULL,
  `zdroj` varchar(40) DEFAULT NULL,
  `poznamka` text DEFAULT NULL,
  `zapisane` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `rodina` varchar(16) DEFAULT NULL,
  `vysledok` text DEFAULT NULL,
  `pocet_commitov` int(11) DEFAULT NULL,
  PRIMARY KEY (`meno`),
  KEY `den` (`den`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `autonomia_suhrn`
CREATE TABLE IF NOT EXISTS `autonomia_suhrn` (
  `obdobie` varchar(8) NOT NULL,
  `od` date NOT NULL,
  `do` date NOT NULL,
  `pocet` int(11) NOT NULL,
  `pocty` longtext NOT NULL,
  `nasadene` longtext NOT NULL,
  `zlyhane` longtext NOT NULL,
  `suhrn` text NOT NULL,
  `zapisane` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`obdobie`,`od`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `bezpecny_web_log`
CREATE TABLE IF NOT EXISTS `bezpecny_web_log` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `url` varchar(500) NOT NULL,
  `domena` varchar(120) NOT NULL,
  `stav` varchar(40) NOT NULL,
  `http_kod` int(11) NOT NULL DEFAULT 0,
  `bajty` int(11) NOT NULL DEFAULT 0,
  `hrozba` varchar(255) DEFAULT '',
  `sha256_obsahu` varchar(64) DEFAULT '',
  PRIMARY KEY (`id`),
  KEY `idx_kedy` (`kedy`),
  KEY `idx_stav` (`stav`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `budiky`
CREATE TABLE IF NOT EXISTS `budiky` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `zariadenie` varchar(120) NOT NULL,
  `typ` enum('budik','casovac') NOT NULL,
  `cas_naplanovany` datetime DEFAULT NULL,
  `popis` varchar(200) DEFAULT NULL,
  `aktivny` tinyint(1) DEFAULT 1,
  `zdrojove_id` varchar(120) DEFAULT NULL,
  `aktualizovane` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_zdroj` (`zariadenie`,`zdrojove_id`),
  KEY `ix_cas` (`cas_naplanovany`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `dlp_audit_log`
CREATE TABLE IF NOT EXISTS `dlp_audit_log` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `kanal` varchar(80) NOT NULL DEFAULT 'litellm',
  `kategoria` varchar(60) NOT NULL,
  `pocet` int(11) NOT NULL DEFAULT 1,
  `odtlacok` varchar(32) NOT NULL DEFAULT '',
  PRIMARY KEY (`id`),
  KEY `idx_kedy` (`kedy`),
  KEY `idx_kategoria` (`kategoria`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `domov_verzie`
CREATE TABLE IF NOT EXISTS `domov_verzie` (
  `verzia` bigint(20) unsigned NOT NULL CHECK (`verzia` > 0),
  `vytvorene` datetime(6) NOT NULL DEFAULT utc_timestamp(6),
  `rola` enum('ceo') NOT NULL DEFAULT 'ceo',
  `operacia` enum('kardea','rano','vecer','odchod','prichod','vratit') NOT NULL,
  `profil` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`profil`)),
  PRIMARY KEY (`verzia`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `dostupnost_denna`
CREATE TABLE IF NOT EXISTS `dostupnost_denna` (
  `datum` date NOT NULL,
  `entity_id` varchar(160) NOT NULL,
  `vzoriek` int(11) DEFAULT 0,
  `vzoriek_ziva` int(11) DEFAULT 0,
  `pomer` decimal(5,2) DEFAULT NULL,
  PRIMARY KEY (`datum`,`entity_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `dozor_epizody`
CREATE TABLE IF NOT EXISTS `dozor_epizody` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `zaznam_id` char(32) NOT NULL,
  `cas_utc` datetime(6) NOT NULL,
  `druh` varchar(32) NOT NULL,
  `zdroj` varchar(64) NOT NULL,
  `kluc_nezhody` varchar(255) DEFAULT NULL,
  `detail` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`detail`)),
  `zasah` varchar(32) NOT NULL,
  `vysledok` varchar(32) NOT NULL,
  `model` varchar(64) DEFAULT NULL,
  `ms_do_napravy` int(10) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `zaznam_id` (`zaznam_id`),
  KEY `cas_utc` (`cas_utc`),
  KEY `kluc_nezhody` (`kluc_nezhody`,`cas_utc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `filo_osobnost`
CREATE TABLE IF NOT EXISTS `filo_osobnost` (
  `id` varchar(63) NOT NULL,
  `meno` text NOT NULL,
  `obdobie` text NOT NULL,
  `skola` text NOT NULL,
  `oblasti` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`oblasti`)),
  `zdroje` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`zdroje`)),
  `odtlacok` char(64) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `filo_dielo`
CREATE TABLE IF NOT EXISTS `filo_dielo` (
  `osobnost` varchar(63) NOT NULL,
  `poradie` int(11) NOT NULL,
  `nazov` text NOT NULL,
  `rok` text NOT NULL,
  `tema` text NOT NULL,
  `zhrnutie` text NOT NULL,
  PRIMARY KEY (`osobnost`,`poradie`),
  CONSTRAINT `filo_dielo_ibfk_1` FOREIGN KEY (`osobnost`) REFERENCES `filo_osobnost` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `filo_mapa`
CREATE TABLE IF NOT EXISTS `filo_mapa` (
  `z` varchar(63) NOT NULL,
  `typ` enum('ovplyvnil','protiklad','tema') NOT NULL,
  `ciel` varchar(63) NOT NULL,
  `opis` text NOT NULL,
  PRIMARY KEY (`z`,`typ`,`ciel`),
  KEY `ciel` (`ciel`),
  CONSTRAINT `filo_mapa_ibfk_1` FOREIGN KEY (`z`) REFERENCES `filo_osobnost` (`id`),
  CONSTRAINT `filo_mapa_ibfk_2` FOREIGN KEY (`ciel`) REFERENCES `filo_osobnost` (`id`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`z` <> `ciel`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `filo_myslienka`
CREATE TABLE IF NOT EXISTS `filo_myslienka` (
  `osobnost` varchar(63) NOT NULL,
  `poradie` int(11) NOT NULL,
  `nazov` text NOT NULL,
  `temy` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`temy`)),
  `opis` text NOT NULL,
  `domacnost` text NOT NULL,
  `vztahy` text NOT NULL,
  `praca` text NOT NULL,
  `vektor_mistral` vector(1024) DEFAULT NULL,
  PRIMARY KEY (`osobnost`,`poradie`),
  CONSTRAINT `filo_myslienka_ibfk_1` FOREIGN KEY (`osobnost`) REFERENCES `filo_osobnost` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `filo_vyrok`
CREATE TABLE IF NOT EXISTS `filo_vyrok` (
  `osobnost` varchar(63) NOT NULL,
  `poradie` int(11) NOT NULL,
  `typ` enum('citat','parafraza') NOT NULL,
  `znenie` varchar(160) NOT NULL,
  `zdroj` text NOT NULL,
  `doklad_volnosti` text DEFAULT NULL,
  PRIMARY KEY (`osobnost`,`poradie`),
  CONSTRAINT `filo_vyrok_ibfk_1` FOREIGN KEY (`osobnost`) REFERENCES `filo_osobnost` (`id`),
  CONSTRAINT `CONSTRAINT_1` CHECK (`typ` = 'parafraza' or coalesce(char_length(trim(`doklad_volnosti`)),0) > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `ha_file_locks`
CREATE TABLE IF NOT EXISTS `ha_file_locks` (
  `target_host` varbinary(255) NOT NULL,
  `file_path` varbinary(255) NOT NULL,
  `holder_agent` varbinary(255) NOT NULL,
  `lease_id` binary(32) NOT NULL,
  `locked_at` datetime(6) NOT NULL,
  `expires_at` datetime(6) NOT NULL,
  `reason` varbinary(255) NOT NULL,
  PRIMARY KEY (`target_host`,`file_path`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `historia_interakcii`
CREATE TABLE IF NOT EXISTS `historia_interakcii` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `cas_utc` datetime(6) NOT NULL,
  `conversation_id` varchar(255) DEFAULT NULL,
  `prepis` longtext NOT NULL,
  `hook_id` varchar(128) DEFAULT NULL,
  `assist_id` varchar(128) DEFAULT NULL,
  `chat_id` varchar(128) DEFAULT NULL,
  `zaznam` longtext NOT NULL CHECK (json_valid(`zaznam`)),
  PRIMARY KEY (`id`),
  UNIQUE KEY `hook_id` (`hook_id`),
  UNIQUE KEY `assist_id` (`assist_id`),
  UNIQUE KEY `chat_id` (`chat_id`),
  KEY `cas_utc` (`cas_utc`),
  KEY `conversation_id` (`conversation_id`,`cas_utc`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `historia_suhrny`
CREATE TABLE IF NOT EXISTS `historia_suhrny` (
  `druh` varchar(16) NOT NULL,
  `od` date NOT NULL,
  `do_ex` date NOT NULL,
  `podpis` char(64) NOT NULL,
  `obsah` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`obsah`)),
  `mapa` tinyint(1) DEFAULT 0,
  `e5` tinyint(1) DEFAULT 0,
  `navrh` tinyint(1) DEFAULT 0,
  `mistral` tinyint(1) DEFAULT 0,
  PRIMARY KEY (`druh`,`od`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `hlasenia`
CREATE TABLE IF NOT EXISTS `hlasenia` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` datetime DEFAULT current_timestamp(),
  `text` text NOT NULL,
  `kde` varchar(160) DEFAULT NULL,
  `hlas` varchar(60) DEFAULT NULL,
  `online` tinyint(1) DEFAULT NULL,
  `uspech` tinyint(1) DEFAULT 1,
  PRIMARY KEY (`id`),
  KEY `ix_cas` (`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `hlasove_body`
CREATE TABLE IF NOT EXISTS `hlasove_body` (
  `bod` varchar(40) NOT NULL,
  `nazov` varchar(80) NOT NULL,
  `ip` varchar(40) NOT NULL,
  `rtsp_user` varchar(80) NOT NULL DEFAULT 'admin',
  `rtsp_cesta` varchar(40) NOT NULL DEFAULT 'stream1',
  `tajomstvo` varchar(80) NOT NULL,
  `repro_entity` varchar(80) NOT NULL,
  `aktivny` tinyint(1) NOT NULL DEFAULT 1,
  `poznamka` varchar(255) DEFAULT NULL,
  `rtsp_url` varchar(255) DEFAULT NULL COMMENT 'Ak vyplnene, pouzije sa doslova. {heslo} a {user} sa dosadia.',
  PRIMARY KEY (`bod`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `hlasove_udalosti`
CREATE TABLE IF NOT EXISTS `hlasove_udalosti` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` timestamp NULL DEFAULT current_timestamp(),
  `bod` varchar(40) NOT NULL,
  `prepis` text DEFAULT NULL,
  `aktivovana` tinyint(1) DEFAULT 0,
  `odpoved` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `cas` (`cas`),
  KEY `bod` (`bod`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `incidents`
CREATE TABLE IF NOT EXISTS `incidents` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `dedup_key` varchar(190) NOT NULL,
  `source_type` varchar(60) NOT NULL,
  `node` varchar(120) DEFAULT NULL,
  `category` varchar(60) DEFAULT NULL,
  `severity` enum('info','warning','critical') NOT NULL DEFAULT 'warning',
  `human_summary` text NOT NULL,
  `detail_json` longtext DEFAULT NULL,
  `tier` enum('L1','L2','L3','resolved','suppressed') NOT NULL DEFAULT 'L1',
  `status` enum('open','remediating','resolved','escalated','suppressed') NOT NULL DEFAULT 'open',
  `inherently_unsolvable` tinyint(1) NOT NULL DEFAULT 0,
  `created_at` datetime NOT NULL DEFAULT current_timestamp(),
  `l1_task_id` int(11) DEFAULT NULL,
  `l1_started_at` datetime DEFAULT NULL,
  `l1_verdict` enum('pending','solved','out_of_scope','timeout','failed','failed_recheck') DEFAULT NULL,
  `l1_model` varchar(100) DEFAULT NULL,
  `l1_notes` text DEFAULT NULL,
  `l2_task_id` int(11) DEFAULT NULL,
  `l2_started_at` datetime DEFAULT NULL,
  `l2_verdict` enum('pending','solved','out_of_scope','timeout','failed','failed_recheck') DEFAULT NULL,
  `l2_model` varchar(100) DEFAULT NULL,
  `l2_notes` text DEFAULT NULL,
  `l3_notified_at` datetime DEFAULT NULL,
  `resolved_at` datetime DEFAULT NULL,
  `resolved_by` varchar(50) DEFAULT NULL,
  `suppressed_reason` varchar(120) DEFAULT NULL,
  `synced_230` tinyint(1) NOT NULL DEFAULT 0,
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `idx_dedup` (`dedup_key`),
  KEY `idx_tier_status` (`tier`,`status`),
  KEY `idx_created` (`created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `iso_kpi_snapshots`
CREATE TABLE IF NOT EXISTS `iso_kpi_snapshots` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `celkove_skore` decimal(4,2) NOT NULL,
  `kpi_splnene` int(11) NOT NULL,
  `kpi_celkom` int(11) NOT NULL,
  `otvorene_nezhody` int(11) NOT NULL DEFAULT 0,
  `dora_json` text DEFAULT NULL,
  `kpi_json` mediumtext DEFAULT NULL,
  `normy_json` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_kedy` (`kedy`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `iso_nezhody`
CREATE TABLE IF NOT EXISTS `iso_nezhody` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kod_kpi` varchar(32) NOT NULL,
  `norma` varchar(64) NOT NULL,
  `popis` varchar(400) NOT NULL,
  `stav` enum('otvorena','v_rieseni','uzavreta') NOT NULL DEFAULT 'otvorena',
  `zamer_id` int(11) DEFAULT NULL,
  `zistene` datetime NOT NULL DEFAULT current_timestamp(),
  `uzavrete` datetime DEFAULT NULL,
  `dokaz_uzavretia` varchar(400) DEFAULT '',
  PRIMARY KEY (`id`),
  KEY `idx_kod_stav` (`kod_kpi`,`stav`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kardea_direktiva`
CREATE TABLE IF NOT EXISTS `kardea_direktiva` (
  `id` int(10) unsigned NOT NULL AUTO_INCREMENT,
  `verzia` varchar(32) NOT NULL,
  `druh` enum('plna','kratka') NOT NULL,
  `text` mediumtext NOT NULL,
  `odtlacok` char(64) NOT NULL,
  `platna` tinyint(1) NOT NULL DEFAULT 1,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_verzia_druh` (`verzia`,`druh`),
  KEY `idx_platna` (`platna`,`druh`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `kardea_novinky`
CREATE TABLE IF NOT EXISTS `kardea_novinky` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `zdroj` varchar(80) NOT NULL,
  `titulok` varchar(255) NOT NULL,
  `url` varchar(500) NOT NULL,
  `zhrnutie` text NOT NULL,
  `kategoria` varchar(80) DEFAULT 'vseobecne',
  `relevance_skore` int(11) DEFAULT 0,
  `spracovane` tinyint(1) DEFAULT 0,
  `zamer_id` int(11) DEFAULT NULL,
  `hash_novinky` varchar(64) NOT NULL,
  `publikovane` datetime DEFAULT NULL,
  `vytvorene` datetime DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `hash_novinky` (`hash_novinky`),
  KEY `idx_spracovane` (`spracovane`),
  KEY `idx_relevance` (`relevance_skore`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `kardea_zamery`
CREATE TABLE IF NOT EXISTS `kardea_zamery` (
  `id` int(10) unsigned NOT NULL AUTO_INCREMENT,
  `nazov` varchar(190) NOT NULL,
  `popis` text NOT NULL,
  `zdovodnenie` text NOT NULL,
  `priorita` tinyint(4) NOT NULL DEFAULT 3,
  `stav` enum('navrhnuty','prebieha','hotovy','zamietnuty','zlyhal','prebieha overenie','zlyhala') NOT NULL DEFAULT 'navrhnuty',
  `zdroj` varchar(255) NOT NULL,
  `overenie` text DEFAULT NULL,
  `vysledok` text DEFAULT NULL,
  `pokusy` int(10) unsigned NOT NULL DEFAULT 0,
  `hash_zamery` varchar(64) NOT NULL,
  `kedy_vznikol` datetime NOT NULL DEFAULT current_timestamp(),
  `kedy_zmeneny` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_hash` (`hash_zamery`),
  UNIQUE KEY `uq_nazov` (`nazov`),
  KEY `idx_stav_priorita` (`stav`,`priorita`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `konverzacie`
CREATE TABLE IF NOT EXISTS `konverzacie` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` datetime DEFAULT current_timestamp(),
  `kanal` varchar(40) DEFAULT 'assist',
  `otazka` text DEFAULT NULL,
  `odpoved` text DEFAULT NULL,
  `model` varchar(80) DEFAULT NULL,
  `uspech` tinyint(1) DEFAULT 1,
  `trvanie_ms` int(11) DEFAULT NULL,
  `run_id` varchar(64) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_run_id` (`run_id`),
  KEY `ix_cas` (`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `llm_model_log`
CREATE TABLE IF NOT EXISTS `llm_model_log` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` datetime NOT NULL DEFAULT current_timestamp(),
  `kanal` varchar(60) DEFAULT NULL,
  `model_req` varchar(80) DEFAULT NULL,
  `model_real` varchar(120) DEFAULT NULL,
  `is_google` tinyint(1) NOT NULL DEFAULT 1 COMMENT '1=Gemini/Vertex, 0=non-Google fallback',
  `zdroj` varchar(16) NOT NULL DEFAULT 'klient',
  PRIMARY KEY (`id`),
  KEY `idx_cas` (`cas`),
  KEY `idx_is_google` (`is_google`,`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `miestnosti`
CREATE TABLE IF NOT EXISTS `miestnosti` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `nazov` varchar(80) NOT NULL,
  `poschodie` varchar(40) DEFAULT NULL,
  `reproduktor` varchar(160) DEFAULT NULL,
  `poznamka` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `nazov` (`nazov`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ocakavane_nedostupne`
CREATE TABLE IF NOT EXISTS `ocakavane_nedostupne` (
  `vzor` varchar(80) NOT NULL,
  `dovod` varchar(255) NOT NULL,
  `kategoria` enum('sezonne','servis','fyzicky_prec','ceka_na_kluce','normalne') NOT NULL,
  `od` date DEFAULT NULL,
  `poznamka` text DEFAULT NULL,
  PRIMARY KEY (`vzor`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `osoby`
CREATE TABLE IF NOT EXISTS `osoby` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `meno` varchar(80) NOT NULL,
  `oslovenie` varchar(80) DEFAULT NULL,
  `rola` varchar(60) DEFAULT NULL,
  `entity_pritomnost` varchar(160) DEFAULT NULL,
  `poznamka` text DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `owner_shared_profiles`
CREATE TABLE IF NOT EXISTS `owner_shared_profiles` (
  `owner_key` varchar(64) NOT NULL,
  `baseline_profile_json` longtext NOT NULL,
  `profile_json` longtext NOT NULL,
  `updated_by` varchar(64) NOT NULL,
  `updated_at` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`owner_key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `pamat_vektory`
CREATE TABLE IF NOT EXISTS `pamat_vektory` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `kolekcia` varchar(60) NOT NULL DEFAULT 'domacnost',
  `text` text NOT NULL,
  `metadata` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`metadata`)),
  `model` varchar(80) DEFAULT 'gemini-embedding-768',
  `vektor` vector(768) NOT NULL,
  `vytvorene` datetime DEFAULT current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `ix_kol` (`kolekcia`),
  VECTOR KEY `vx` (`vektor`) `DISTANCE`='cosine'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `pamat_vektory_mistral`
CREATE TABLE IF NOT EXISTS `pamat_vektory_mistral` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `kolekcia` varchar(255) NOT NULL,
  `text` longtext NOT NULL,
  `metadata` longtext DEFAULT NULL,
  `model` varchar(64) NOT NULL,
  `vektor` vector(1024) NOT NULL,
  `odtlacok` binary(32) GENERATED ALWAYS AS (unhex(sha2(`text`,256))) STORED,
  PRIMARY KEY (`id`),
  UNIQUE KEY `model_text` (`model`,`odtlacok`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `pamatove_mapy`
CREATE TABLE IF NOT EXISTS `pamatove_mapy` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `mapa_kategoria` varchar(60) NOT NULL COMMENT 'topologia, klima_komfort, multimedia, denny_rezim, zvyky_osob, bezpecnost, nastroje_haka',
  `entita_typ` varchar(40) NOT NULL COMMENT 'miestnost, zariadenie, osoba, zvyk, casovy_vzorec, nastroj',
  `multimodalny_typ` enum('text','obraz','zvuk','telemetria','hybrid') NOT NULL DEFAULT 'text',
  `entita_id` varchar(100) NOT NULL,
  `nazov` varchar(160) NOT NULL,
  `vztahy_json` longtext DEFAULT NULL COMMENT 'strukturovane prepojenia na ine entity a HA objekty',
  `media_url` varchar(500) DEFAULT NULL,
  `semanticky_popis` text NOT NULL COMMENT 'ludsky zrozumitelny slovensky fakt pre vektorovy embedding',
  `detaily_json` longtext DEFAULT NULL,
  `vektor` vector(768) DEFAULT NULL COMMENT 'nativny vektorovy embedding 768 dimenzii',
  `dovera_skore` tinyint(3) unsigned DEFAULT 80 COMMENT '1-100 doveryhodnost znalosti',
  `vyskytov_pocet` int(10) unsigned DEFAULT 1,
  `zdroj_typ` varchar(60) DEFAULT 'hlasove_udalosti' COMMENT 'hlasove_udalosti, konverzacie, ha_stav, autonomny_vyskum',
  `posledny_vyskyt` datetime DEFAULT current_timestamp(),
  `created_at` datetime DEFAULT current_timestamp(),
  `updated_at` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `vektor_mistral` vector(1024) DEFAULT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uq_entita` (`mapa_kategoria`,`entita_typ`,`entita_id`),
  KEY `idx_kategoria` (`mapa_kategoria`),
  KEY `idx_entita_typ` (`entita_typ`),
  KEY `idx_dovera` (`dovera_skore`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `portal_podorys`
CREATE TABLE IF NOT EXISTS `portal_podorys` (
  `verzia` bigint(20) unsigned NOT NULL CHECK (`verzia` > 0),
  `udaje` mediumtext NOT NULL,
  `kto` varchar(12) NOT NULL,
  `kedy` datetime(6) NOT NULL DEFAULT utc_timestamp(6),
  PRIMARY KEY (`verzia`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `portal_stare_tokeny`
CREATE TABLE IF NOT EXISTS `portal_stare_tokeny` (
  `odtlacok` char(64) NOT NULL,
  `zariadenie` char(32) NOT NULL,
  `vymena` bigint(20) NOT NULL,
  PRIMARY KEY (`odtlacok`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `portal_ucty`
CREATE TABLE IF NOT EXISTS `portal_ucty` (
  `rola` varchar(12) NOT NULL,
  `meno` varchar(48) DEFAULT NULL,
  `stav` varchar(12) NOT NULL,
  `sol` char(32) DEFAULT NULL,
  `odtlacok` char(64) DEFAULT NULL,
  `totp` char(96) DEFAULT NULL,
  `krok` bigint(20) NOT NULL DEFAULT 0,
  `verzia` bigint(20) NOT NULL DEFAULT 0,
  `vytvorene` datetime DEFAULT NULL,
  `prihlasene` datetime DEFAULT NULL,
  `pozvanka` char(64) DEFAULT NULL,
  `platnost` bigint(20) DEFAULT NULL,
  PRIMARY KEY (`rola`),
  UNIQUE KEY `meno` (`meno`),
  UNIQUE KEY `pozvanka` (`pozvanka`)
) ENGINE=InnoDB DEFAULT CHARSET=ascii COLLATE=ascii_bin;

-- Tabulka `portal_zariadenia`
CREATE TABLE IF NOT EXISTS `portal_zariadenia` (
  `id` char(32) NOT NULL,
  `rola` varchar(12) NOT NULL,
  `verzia` bigint(20) NOT NULL,
  `verejna` tinyint(4) NOT NULL,
  `nazov` varchar(80) NOT NULL,
  `posledne` bigint(20) NOT NULL,
  `dovera` char(64) DEFAULT NULL,
  `dovera_do` bigint(20) NOT NULL DEFAULT 0,
  `relacia` char(64) DEFAULT NULL,
  `trvala` tinyint(4) NOT NULL,
  `platnost` bigint(20) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `dovera` (`dovera`),
  UNIQUE KEY `relacia` (`relacia`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

-- Tabulka `portal_zmeny`
CREATE TABLE IF NOT EXISTS `portal_zmeny` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `kto` varchar(8) NOT NULL,
  `typ` varchar(32) NOT NULL,
  `ruka` varchar(8) NOT NULL,
  `ciel` varchar(200) NOT NULL,
  `polia` text NOT NULL,
  `zamer_id` int(11) DEFAULT NULL,
  `rozhodnutie` varchar(12) DEFAULT NULL,
  `rozhodol` varchar(12) DEFAULT NULL,
  `kedy_rozhodnutia` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `zamer_id` (`zamer_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `poznatky`
CREATE TABLE IF NOT EXISTS `poznatky` (
  `id` varchar(60) NOT NULL,
  `osoba` varchar(24) NOT NULL,
  `situacie` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`situacie`)),
  `potreba` varchar(300) NOT NULL,
  `sprav` varchar(400) NOT NULL,
  `nerob` varchar(300) NOT NULL DEFAULT '',
  `dokazy` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`dokazy`)),
  `opora` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`opora`)),
  `dovera` tinyint(3) unsigned NOT NULL DEFAULT 40,
  `stav` enum('plati','overuje_sa','vyradeny') NOT NULL DEFAULT 'overuje_sa',
  `dobre` int(10) unsigned NOT NULL DEFAULT 0,
  `zle` int(10) unsigned NOT NULL DEFAULT 0,
  `autor` varchar(60) NOT NULL,
  `vytvorene` datetime NOT NULL DEFAULT current_timestamp(),
  `zmenene` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `vam` varchar(300) NOT NULL DEFAULT '',
  `robim` varchar(400) NOT NULL DEFAULT '',
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `poznatky_pouzitie`
CREATE TABLE IF NOT EXISTS `poznatky_pouzitie` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `poznatok` varchar(60) NOT NULL,
  `otazka` varchar(200) NOT NULL,
  `kanal` varchar(20) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `kedy` (`kedy`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `rutiny`
CREATE TABLE IF NOT EXISTS `rutiny` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `nazov` varchar(160) NOT NULL,
  `popis` text DEFAULT NULL,
  `spustac` varchar(200) DEFAULT NULL,
  `cas` time DEFAULT NULL,
  `entity_automatizacie` varchar(160) DEFAULT NULL,
  `aktivna` tinyint(1) DEFAULT 1,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `spotreba_sluzieb`
CREATE TABLE IF NOT EXISTS `spotreba_sluzieb` (
  `id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `cas` datetime(6) NOT NULL,
  `sluzba` varchar(64) NOT NULL,
  `minute` bigint(20) unsigned NOT NULL,
  `strop` bigint(20) unsigned NOT NULL,
  `obnova` bigint(20) unsigned NOT NULL,
  `odhad` bigint(20) unsigned DEFAULT NULL,
  `stav` varchar(16) DEFAULT NULL,
  `volne_na_den` bigint(20) unsigned DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `sluzba` (`sluzba`,`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `stav_historia`
CREATE TABLE IF NOT EXISTS `stav_historia` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` datetime NOT NULL DEFAULT current_timestamp(),
  `entity_id` varchar(160) NOT NULL,
  `stav` varchar(255) DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_cas` (`cas`),
  KEY `ix_ent_cas` (`entity_id`,`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ucenie_denna_uspesnost`
CREATE TABLE IF NOT EXISTS `ucenie_denna_uspesnost` (
  `den` date NOT NULL,
  `celkom` int(11) NOT NULL DEFAULT 0,
  `skusok` int(11) NOT NULL DEFAULT 0,
  `posudenych` int(11) NOT NULL DEFAULT 0,
  `spravnych` int(11) NOT NULL DEFAULT 0,
  `chybnych` int(11) NOT NULL DEFAULT 0,
  `neznama_rodina` int(11) NOT NULL DEFAULT 0,
  `neposudenych` int(11) NOT NULL DEFAULT 0,
  `do_30_min` int(11) NOT NULL DEFAULT 0,
  `pct` double DEFAULT NULL,
  `aktualizovane` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`den`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ucenie_hodnotenie`
CREATE TABLE IF NOT EXISTS `ucenie_hodnotenie` (
  `run_id` varchar(64) NOT NULL,
  `cas` datetime NOT NULL,
  `kategoria` varchar(20) NOT NULL,
  `dovod` varchar(255) DEFAULT NULL,
  `otazka_norm` varchar(140) DEFAULT NULL,
  `spracovane` tinyint(1) DEFAULT 0,
  `tema` varchar(40) DEFAULT '',
  `naprava_id` int(11) DEFAULT NULL,
  PRIMARY KEY (`run_id`),
  KEY `kategoria` (`kategoria`),
  KEY `otazka_norm` (`otazka_norm`),
  KEY `tema` (`tema`),
  KEY `naprava_id` (`naprava_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ucenie_hodnotenie_llm`
CREATE TABLE IF NOT EXISTS `ucenie_hodnotenie_llm` (
  `run_id` varchar(64) NOT NULL,
  `cas_rozhovoru` datetime NOT NULL,
  `cas_posudku` datetime NOT NULL DEFAULT current_timestamp(),
  `verdikt` varchar(24) DEFAULT NULL,
  `ako_mala_zniet` varchar(600) DEFAULT NULL,
  `rodina_hodnotitela` varchar(16) NOT NULL DEFAULT '',
  `rodina_autora` varchar(16) NOT NULL DEFAULT '',
  `model_hodnotitela` varchar(120) DEFAULT NULL,
  `skuska` tinyint(1) NOT NULL DEFAULT 0,
  `do_30_min` tinyint(1) NOT NULL DEFAULT 0,
  `pokusy` int(11) NOT NULL DEFAULT 0,
  `dalsi_pokus` datetime DEFAULT NULL,
  `zamer_id` int(11) DEFAULT NULL,
  `preverene_textom` tinyint(1) NOT NULL DEFAULT 0,
  PRIMARY KEY (`run_id`),
  KEY `verdikt` (`verdikt`),
  KEY `cas_rozhovoru` (`cas_rozhovoru`),
  KEY `zamer_id` (`zamer_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ucenie_naprava`
CREATE TABLE IF NOT EXISTS `ucenie_naprava` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `podpis` varchar(140) NOT NULL,
  `vzor` varchar(255) DEFAULT NULL,
  `typ` varchar(20) NOT NULL,
  `stav` varchar(20) NOT NULL DEFAULT 'otvorena',
  `dovod` varchar(255) DEFAULT NULL,
  `zamer_id` int(11) DEFAULT NULL,
  `pokusy` int(11) NOT NULL DEFAULT 0,
  `opravene_od` datetime DEFAULT NULL,
  `overene` datetime DEFAULT NULL,
  `vytvorene` datetime NOT NULL DEFAULT current_timestamp(),
  `zmenene` datetime NOT NULL DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  KEY `stav` (`stav`),
  KEY `podpis` (`podpis`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `udalosti`
CREATE TABLE IF NOT EXISTS `udalosti` (
  `id` bigint(20) NOT NULL AUTO_INCREMENT,
  `cas` datetime NOT NULL DEFAULT current_timestamp(),
  `typ` varchar(60) NOT NULL,
  `entity_id` varchar(160) DEFAULT NULL,
  `popis` text NOT NULL,
  `zavaznost` enum('info','vsimni','varovanie','kriticke') DEFAULT 'info',
  `zdroj` varchar(60) DEFAULT 'kardea',
  `vyriesene` tinyint(1) DEFAULT 0,
  PRIMARY KEY (`id`),
  KEY `ix_cas` (`cas`),
  KEY `ix_typ` (`typ`),
  KEY `ix_zav` (`zavaznost`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `udrzba_log`
CREATE TABLE IF NOT EXISTS `udrzba_log` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kedy` datetime NOT NULL DEFAULT current_timestamp(),
  `stav` varchar(32) NOT NULL,
  `aktualizovane_baliky` int(11) NOT NULL DEFAULT 0,
  `cakajuce_baliky` int(11) NOT NULL DEFAULT 0,
  `opravene_sluzby` int(11) NOT NULL DEFAULT 0,
  `opravene_prava` int(11) NOT NULL DEFAULT 0,
  `volne_miesto_pct` decimal(5,2) NOT NULL DEFAULT 0.00,
  `sbom_poloziek` int(11) NOT NULL DEFAULT 0,
  `zdravie_ok` tinyint(1) NOT NULL DEFAULT 1,
  `detail_json` text DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `idx_kedy` (`kedy`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ulohy`
CREATE TABLE IF NOT EXISTS `ulohy` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `nazov` varchar(200) NOT NULL,
  `popis` text DEFAULT NULL,
  `stav` enum('nova','prebieha','caka_na_cloveka','hotova','zrusena') DEFAULT 'nova',
  `priorita` tinyint(4) DEFAULT 5,
  `termin` date DEFAULT NULL,
  `vytvorene` datetime DEFAULT current_timestamp(),
  `dokoncene` datetime DEFAULT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_stav` (`stav`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `vizualne_spomienky`
CREATE TABLE IF NOT EXISTS `vizualne_spomienky` (
  `polozka_id` bigint(20) unsigned NOT NULL AUTO_INCREMENT,
  `cesta_suboru` varchar(900) NOT NULL,
  `cesta_hash` char(40) NOT NULL,
  `autor` varchar(64) DEFAULT NULL,
  `cas_vzniku` datetime DEFAULT NULL,
  `lokalita` varchar(255) DEFAULT NULL,
  `popis_sceny` text NOT NULL,
  `osoby_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`osoby_json`)),
  `aktivity_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`aktivity_json`)),
  `gastronomia_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`gastronomia_json`)),
  `objekty_json` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin DEFAULT NULL CHECK (json_valid(`objekty_json`)),
  `vektor` vector(768) DEFAULT NULL,
  `dovera` float DEFAULT 1,
  `created_at` datetime DEFAULT current_timestamp(),
  `updated_at` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  `vektor_mistral` vector(1024) DEFAULT NULL,
  PRIMARY KEY (`polozka_id`),
  UNIQUE KEY `uq_vs_hash` (`cesta_hash`),
  KEY `ix_vs_cas` (`cas_vzniku`),
  KEY `ix_vs_autor` (`autor`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `zariadenia`
CREATE TABLE IF NOT EXISTS `zariadenia` (
  `entity_id` varchar(160) NOT NULL,
  `domena` varchar(40) NOT NULL,
  `nazov_ha` varchar(200) DEFAULT NULL,
  `nazov_sk` varchar(200) DEFAULT NULL,
  `miestnost` varchar(80) DEFAULT NULL,
  `kategoria` varchar(60) DEFAULT NULL,
  `integracia` varchar(60) DEFAULT NULL,
  `vyrobca` varchar(80) DEFAULT NULL,
  `model` varchar(120) DEFAULT NULL,
  `ip` varchar(45) DEFAULT NULL,
  `mac` varchar(32) DEFAULT NULL,
  `kriticke` tinyint(1) DEFAULT 0,
  `ovladatelne` tinyint(1) DEFAULT 0,
  `sprístupnene_kardei` tinyint(1) DEFAULT 0,
  `stav_posledny` varchar(255) DEFAULT NULL,
  `posledny_zivy` datetime DEFAULT NULL,
  `prvy_videny` datetime DEFAULT current_timestamp(),
  `poznamka` text DEFAULT NULL,
  `aktivne` tinyint(1) NOT NULL DEFAULT 1,
  `updated_at` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`entity_id`),
  KEY `ix_dom` (`domena`),
  KEY `ix_miest` (`miestnost`),
  KEY `ix_integ` (`integracia`),
  KEY `ix_stav` (`stav_posledny`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Tabulka `ziva_skuska_log`
CREATE TABLE IF NOT EXISTS `ziva_skuska_log` (
  `id` char(36) NOT NULL,
  `cas` datetime(6) NOT NULL,
  `agent` varchar(100) NOT NULL,
  `miestnost` varchar(100) NOT NULL,
  `text` text NOT NULL,
  `odpoved` longtext DEFAULT NULL,
  `stav_pred` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`stav_pred`)),
  `stav_po` longtext CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL CHECK (json_valid(`stav_po`)),
  `navrat_ok` tinyint(1) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `cas` (`cas`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_uca1400_ai_ci;

-- Tabulka `znalosti`
CREATE TABLE IF NOT EXISTS `znalosti` (
  `id` int(11) NOT NULL AUTO_INCREMENT,
  `kluc` varchar(160) NOT NULL,
  `hodnota` text NOT NULL,
  `kategoria` varchar(60) DEFAULT NULL,
  `zdroj` varchar(80) DEFAULT NULL,
  `dolezitost` tinyint(4) DEFAULT 5,
  `platne_od` date DEFAULT NULL,
  `platne_do` date DEFAULT NULL,
  `updated_at` datetime DEFAULT current_timestamp() ON UPDATE current_timestamp(),
  PRIMARY KEY (`id`),
  UNIQUE KEY `kluc` (`kluc`),
  KEY `ix_kat` (`kategoria`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- Pohlad `portal_portrety` (bez konkretnych mien osob, SQL SECURITY INVOKER)
CREATE OR REPLACE SQL SECURITY INVOKER VIEW `portal_portrety` AS
SELECT substr(`pamatove_mapy`.`entita_id`,9) AS `osoba`,
       `pamatove_mapy`.`semanticky_popis` AS `popis`
FROM `pamatove_mapy`
WHERE `pamatove_mapy`.`mapa_kategoria` = 'rodina_profil'
  AND `pamatove_mapy`.`entita_typ` = 'portret';
