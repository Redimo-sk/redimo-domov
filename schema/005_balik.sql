-- Redimo Domov - schema ponuky doplnkov pre Redimo (MariaDB 11.8)
-- Idempotentne: kazdy prikaz sa da spustit opakovane. Vsetky casy zapisuje klient v UTC.
-- Archiv a znenie podmienok lezia v /var/lib/kardea/baliky/ponuky/ pod svojim odtlackom, tu je len stav.
SET NAMES utf8mb4;

INSERT IGNORE INTO `rd_schema` (`verzia`,`popis`) VALUES (5,'balik - doplnky ponuknute Redimu');

-- Tabulka `kanal_baliky`: jeden riadok na archiv; `sprava` je id poslednej ponuky v `kanal_odchadzajuce`
-- `prijatie`: cas odoslania ponuky, pre ktore stav plati. Po novom odoslani tej istej ponuky (obnova Redima
-- zo zalohy) sa lisi od `kanal_odchadzajuce.odoslane` a archiv sa nahra znova.
CREATE TABLE IF NOT EXISTS `kanal_baliky` (
  `odtlacok` char(64) NOT NULL,
  `doplnok` varchar(24) NOT NULL,
  `sprava` char(36) NOT NULL,
  `podmienky_sha256` char(64) NOT NULL,
  `stav` enum('caka','nahrany','odmietnuty','zmeskany') NOT NULL DEFAULT 'caka',
  `prijatie` datetime DEFAULT NULL,
  `kod` varchar(64) DEFAULT NULL,
  `zmenene` datetime NOT NULL,
  PRIMARY KEY (`odtlacok`),
  UNIQUE KEY `uq_sprava` (`sprava`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;
