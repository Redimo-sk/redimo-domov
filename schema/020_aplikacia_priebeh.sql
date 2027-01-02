SET NAMES utf8mb4;

CREATE TABLE IF NOT EXISTS `aplikacia_priebeh` (
  `id` char(32) NOT NULL,
  `kedy` bigint NOT NULL,
  `izba` varchar(100) NOT NULL,
  `sukromne` tinyint NOT NULL,
  `obsah` text NOT NULL,
  PRIMARY KEY (`id`),
  KEY `cas` (`kedy`, `id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE VIEW IF NOT EXISTS `aplikacia_priebeh_dospeli` AS
  SELECT id, kedy, izba, obsah FROM aplikacia_priebeh WHERE sukromne = 0;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (20,'aplikacia - priebeh domu');
