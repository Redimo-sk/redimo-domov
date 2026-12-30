-- Krok 15. Každý dom vedie svoju evidenciu. Odkazy pre UKS sú samostatné.
SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `aplikacia_merace` (
  `dom` char(22) NOT NULL,
  `id` char(36) NOT NULL,
  `druh` varchar(32) NOT NULL,
  `cislo` varchar(48) NOT NULL,
  `jednotka` varchar(3) NOT NULL,
  `zaciatok` char(25) NOT NULL,
  `predchodca` char(36) DEFAULT NULL,
  PRIMARY KEY (dom,id), UNIQUE (dom,druh,cislo), UNIQUE (dom,predchodca)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_ciselniky` (
  `dom` char(22) NOT NULL,
  `id` char(36) NOT NULL,
  `merac` char(36) NOT NULL,
  `kod` varchar(48) NOT NULL,
  `smer` varchar(8) NOT NULL,
  `miesta` tinyint NOT NULL,
  `nasobitel` varchar(19) NOT NULL,
  PRIMARY KEY (dom,id), UNIQUE (dom,merac,kod)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `aplikacia_odpocty` (
  `poradie` bigint unsigned NOT NULL AUTO_INCREMENT,
  `dom` char(22) NOT NULL,
  `id` char(36) NOT NULL,
  `ciselnik` char(36) NOT NULL,
  `merane` char(25) NOT NULL,
  `hodnota` varchar(19) NOT NULL,
  `autor` char(22) NOT NULL,
  `zapisane` char(25) NOT NULL,
  `opravuje` char(36) DEFAULT NULL,
  PRIMARY KEY (poradie), UNIQUE (dom,id), UNIQUE (dom,opravuje),
  INDEX (dom,poradie), INDEX (dom,ciselnik,merane)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (10,'miestne merace, ciselniky a odpocty');
