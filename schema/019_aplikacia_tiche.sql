SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `aplikacia_tiche` (
  `id` varchar(64) NOT NULL,
  `kluc` varchar(300) NOT NULL,
  `sprava` varchar(300) NOT NULL,
  `osoba` varchar(22) NOT NULL,
  `kedy` char(20) NOT NULL,
  `opravene` char(20) DEFAULT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (19,'aplikacia - stisenie hlaseni');
