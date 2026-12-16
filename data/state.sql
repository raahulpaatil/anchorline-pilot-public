BEGIN TRANSACTION;
CREATE TABLE directives(
  id INTEGER PRIMARY KEY, email_id TEXT, at TEXT, raw TEXT, changes TEXT, note TEXT);
CREATE TABLE emails(
  message_id TEXT PRIMARY KEY, direction TEXT, from_addr TEXT, to_addr TEXT, subject TEXT,
  body TEXT, at TEXT, trusted INTEGER, handled TEXT, folder TEXT);
INSERT INTO "emails" VALUES('<63c0b77b1b8c1f460047cdbf184840936417bfdc-20079894-111880109@google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:03:12.624579+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<Dlqcl_Ur2yH-xAd4BClYZQ@notifications.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:03:12.624709+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<3613676f.BAAACgp1kukAAc8FrLoAAJsqJyAAAYKJLO8AACknAAuiCgBrGSVW@mailjet.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541104+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010901a25a77d627-71eb3af6-793b-4fd1-813f-073ab38667dd-000000@ap-south-1.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541216+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<f425f232-cd1a-4d9e-8c4f-376b4a85afbb@account.meta.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541262+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<1796820336819.hsbc.6426610008.5878833.0@informationservices.hsbc.bank.in>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541308+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010101a25aadfa51-5557a392-cc74-492c-a7bd-9f3a9d668f34-000000@us-west-2.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541349+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co (in spam folder)','SPAM');
INSERT INTO "emails" VALUES('<20261209124952.0FAAAC0000AE@smtpgcus-25-rl.pepipost.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541392+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<BM7CwxXaSQm3Azz-6A2JsA@geopod-ismtpd-90>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541428+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<_WDsWG2WTHiO6bEU1LMFWw@geopod-ismtpd-7>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541463+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co (in spam folder)','SPAM');
INSERT INTO "emails" VALUES('<20261209195332.602633187965@charon.sg.c.broadside.co>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541495+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<6b1972f5.326a259f.9b8ef.01f6SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541527+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<6b1972ff.ec0c5170.8ec3d.8341SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541560+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010101a25b693b3d-76c0713c-720a-478c-af29-b22cf868d74c-000000@us-west-2.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541593+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<141832938049817.1796830049.015320777893066-openerp-4013801-event.registration@prod-ishaprs-frontend-web-node-ec2-172.31.14.9>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541631+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<645591047608692.1796830211.995894432067871-openerp-4013801-event.registration@prod-ishaprs-cron-node-ec2-172.31.26.43>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541678+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010101a25b9daadd-d4e9a090-9777-46c1-a676-e01273fd8b52-000000@us-west-2.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541716+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010001a25baada2f-ace57b6d-8d17-460f-b14a-f30c796323e5-000000@email.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541749+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co (in spam folder)','SPAM');
INSERT INTO "emails" VALUES('<6b19869f.1ea516d3.315593.7db3SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541782+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<6b1986a9.71ca4920.d8ac5.86c4SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541812+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<010101a25bb60867-e91b9b36-3abd-42bb-bc67-64ae0490bb68-000000@us-west-2.amazonses.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541845+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<txvfui17967555810494627@camsonline.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541883+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<1796835663115.7b88cc4f-65c3-4d08-9ac7-625a83602c87@bf54x.hubspotemail.net>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541929+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<ebujsv17967546948371313@phonepe.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.541973+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<4fcbd721-3bac-41b4-99c5-77d6b1ecb228@facebookmail.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542020+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<mcdhqg17968437615514377@camsonline.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542085+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<880678358.18701964.1796858132554@emailsenderunified-94fbf485d-66k2v>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542147+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<1796858382960.alerts.2324984010.2072361.7658826072@mail.hsbc.bank.in>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542186+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<ff8e77742b19e652cf8314c2002f3fd475990b01-20400679-111933496@google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542224+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<20261210032149.24106C000094@smtpgcus19-rl.pepipost.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542267+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<1367400338.171978.1796875628426@marketo-platform--email-sender-prod-batch-cluster-98667764hlwc2>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542302+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<IOhTih2fRMGNNUtCiB5dxA@geopod-ismtpd-6>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542351+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<qoUJ4diIRr68gxv8nLvuNA@geopod-ismtpd-147>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542395+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<93604816117872156@ncdelivery.comm.adidas.in>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542433+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<20261210051027.5dd5dc4ed4af8ced@n.dribbble.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542469+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<1796883186748922558.2.7264516541756258326@169.254.38.229>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542560+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<6b1a5066.2bb4bc69.1deeba.eda8SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542593+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<6b1a5071.7d84498e.2924e.c635SMTPIN_ADDED_BROKEN@mx.google.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542626+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<eb0be086-b26f-e746-548a-0bbe1812f216@homeservices.nobroker.in>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542662+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co (in spam folder)','SPAM');
INSERT INTO "emails" VALUES('<sHqHXknDQ1Swsx3Wmlylwg@geopod-ismtpd-0>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542695+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<94ee5792-e9bb-40d1-a9ab-6ebee3020ab5@och3-node2>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542726+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
INSERT INTO "emails" VALUES('<E1030004-18EFD79380BB5D9B-6B7F9144@shopify.com>','in','[other sender]','','[not stored]','[not stored]','2026-12-16T09:48:18.542761+00:00',0,'ignored: sender is not the authorised address squad_1@pg27.mesaschool.co','INBOX');
CREATE TABLE equity(
  at TEXT, day TEXT, equity REAL, cash REAL, positions_value REAL);
CREATE TABLE jobs_done(day TEXT, job TEXT, PRIMARY KEY(day, job));
CREATE TABLE kv(k TEXT PRIMARY KEY, v TEXT);
INSERT INTO "kv" VALUES('imap_state','{"after": 1796891685, "seen": ["1a25a39df2f890cb", "1a25a77d941cc5a4", "1a25a7ec2690dc09", "1a25ad686c3a2b03", "1a25ae1d43a1c210", "1a25aeeced13e094", "1a25b00e6a0918b9", "1a25b3bffde30a2a", "1a25b5d7402cf6fb", "1a25b690e5fdb640", "1a25b6937feea3da", "1a25b693da5dcfbe", "1a25b6d62d1eaf17", "1a25b6d88d3a2a3d", "1a25b9dad9a2b70b", "1a25baadbe92fd20", "1a25bb5df6e3b708", "1a25bb6052cd7410", "1a25bb60b9880b96", "1a25bbe7b3a2113a", "1a25bc6551d8e1ed", "1a25be419d2af688", "1a25bf685edd5463", "1a25c9c8b4ab95e0", "1a25d181460fe480", "1a25d1b10419ba29", "1a25d49be26b6e34", "1a25df8b7a1aa560", "1a25e2231be87911", "1a25e3a1f1294b85", "1a25e559f857f3f5", "1a25e5bced07079a", "1a25e5c2bfd7c366", "1a25e9599ab72e69", "1a25eca13ab69ef3", "1a25eca39306050a", "1a25ed658a1fef2f", "1a25ee4b45510df9", "1a25f1112a45333c", "1a25f1907a2b3fb0"]}');
CREATE TABLE news(
  id TEXT PRIMARY KEY, source_id TEXT, title TEXT, url TEXT, published_at TEXT,
  symbol TEXT, score REAL, direction TEXT, rationale TEXT, fetched_at TEXT,
  link_ok INTEGER, link_note TEXT, link_checked_at TEXT, acted INTEGER DEFAULT 0, exclusion TEXT);
CREATE TABLE plan(
  day TEXT, news_id TEXT, symbol TEXT, score REAL, note TEXT, PRIMARY KEY(day, news_id));
CREATE TABLE reports(
  day TEXT PRIMARY KEY, sent_at TEXT, subject TEXT, body TEXT, quiet INTEGER);
CREATE TABLE runs(
  id INTEGER PRIMARY KEY, job TEXT, day TEXT, started_at TEXT, ended_at TEXT,
  duration_s REAL, api_calls INTEGER, llm_tokens INTEGER, cost_usd REAL, ok INTEGER, note TEXT);
INSERT INTO "runs" VALUES(1,'mail','2026-12-16','2026-12-16T09:03:10+00:00','2026-12-16T09:03:12.624866+00:00',1.908,0,0,2.54431065199999808e-04,1,'2 new mail, 0 directive(s)');
INSERT INTO "runs" VALUES(2,'mail','2026-12-16','2026-12-16T09:28:11+00:00','2026-12-16T09:28:12.008632+00:00',0.464,0,0,6.18315078666664e-05,0,'error: b''[ALERT] Invalid credentials (Failure)''');
INSERT INTO "runs" VALUES(3,'mail','2026-12-16','2026-12-16T09:48:13+00:00','2026-12-16T09:48:18.542859+00:00',5.276,0,0,7.03450324666666485e-04,1,'40 new mail, 0 directive(s), 4 found in SPAM folder');
CREATE TABLE source_log(
  id INTEGER PRIMARY KEY, at TEXT, source_id TEXT, event TEXT, detail TEXT, trust REAL);
CREATE TABLE sources(
  id TEXT PRIMARY KEY, name TEXT, kind TEXT, url TEXT,
  status TEXT,              -- followed | dropped | candidate
  status_reason TEXT, status_at TEXT,
  wins REAL DEFAULT 2, losses REAL DEFAULT 2,   -- Beta(2,2) prior => trust 0.5
  trades_n INTEGER DEFAULT 0, last_ok_at TEXT, last_items INTEGER DEFAULT 0);
INSERT INTO "sources" VALUES('sec_8k','SEC EDGAR current 8-K filings','sec','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=8-K&count=100&output=atom','candidate','not yet probed','2026-12-16T08:42:14.358757+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_all','PR Newswire: all news releases','pr','https://www.prnewswire.com/rss/news-releases-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358864+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_earnings','PR Newswire: earnings','pr','https://www.prnewswire.com/rss/financial-services-latest-news/earnings-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358878+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('sec_6k','SEC EDGAR current 6-K filings (foreign issuers)','sec','https://www.sec.gov/cgi-bin/browse-edgar?action=getcurrent&type=6-K&count=100&output=atom','candidate','not yet probed','2026-12-16T08:42:14.358909+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_dividends','PR Newswire: dividends','pr','https://www.prnewswire.com/rss/financial-services-latest-news/dividends-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358922+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_mna','PR Newswire: mergers and acquisitions','pr','https://www.prnewswire.com/rss/financial-services-latest-news/mergers-and-acquisitions-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358929+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_contracts','PR Newswire: contracts','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/contracts-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358935+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_fda','PR Newswire: FDA approvals','pr','https://www.prnewswire.com/rss/health-latest-news/fda-approval-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358941+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_health','PR Newswire: health and biotech','pr','https://www.prnewswire.com/rss/health-latest-news/health-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358946+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_finance','PR Newswire: financial services','pr','https://www.prnewswire.com/rss/financial-services-latest-news/financial-services-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358952+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_tech','PR Newswire: technology','pr','https://www.prnewswire.com/rss/technology-latest-news/technology-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358957+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_energy','PR Newswire: energy','pr','https://www.prnewswire.com/rss/energy-latest-news/energy-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358963+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_industry','PR Newswire: industry and manufacturing','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/heavy-industry-manufacturing-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358968+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_auto','PR Newswire: automotive','pr','https://www.prnewswire.com/rss/automotive-transportation-latest-news/automotive-transportation-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358974+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_retail','PR Newswire: consumer and retail','pr','https://www.prnewswire.com/rss/consumer-products-retail-latest-news/consumer-products-retail-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358979+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_telecom','PR Newswire: telecommunications','pr','https://www.prnewswire.com/rss/telecommunications-latest-news/telecommunications-latest-news-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358985+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_pharma','PR Newswire: pharmaceuticals','pr','https://www.prnewswire.com/rss/health-latest-news/medical-pharmaceuticals-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358991+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_devices','PR Newswire: medical devices','pr','https://www.prnewswire.com/rss/health-latest-news/medical-equipment-list.rss','candidate','not yet probed','2026-12-16T08:42:14.358996+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_software','PR Newswire: software','pr','https://www.prnewswire.com/rss/technology-latest-news/computer-software-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359002+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_oil','PR Newswire: oil and gas','pr','https://www.prnewswire.com/rss/energy-latest-news/oil-energy-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359007+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_utilities','PR Newswire: utilities','pr','https://www.prnewswire.com/rss/energy-latest-news/utilities-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359013+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_banking','PR Newswire: banking','pr','https://www.prnewswire.com/rss/financial-services-latest-news/banking-financial-services-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359024+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_aero','PR Newswire: aerospace and defense','pr','https://www.prnewswire.com/rss/heavy-industry-manufacturing-latest-news/aerospace-defense-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359030+00:00',2.0,2.0,0,NULL,0);
INSERT INTO "sources" VALUES('prn_analyst','PR Newswire: analyst recommendations','pr','https://www.prnewswire.com/rss/financial-services-latest-news/analyst-recommendations-list.rss','candidate','not yet probed','2026-12-16T08:42:14.359036+00:00',2.0,2.0,0,NULL,0);
CREATE TABLE trades(           -- one row per round trip
  id INTEGER PRIMARY KEY, symbol TEXT, source_id TEXT, news_id TEXT,
  reason TEXT, news_url TEXT, news_title TEXT, news_published_at TEXT,
  entry_order_id TEXT, entry_submitted_at TEXT, entry_date TEXT,
  entry_qty REAL, entry_price REAL, entry_filled_at TEXT, entry_notional REAL,
  exit_order_id TEXT, exit_submitted_at TEXT, exit_qty REAL, exit_price REAL,
  exit_filled_at TEXT, exit_reason TEXT, pnl REAL, pnl_pct REAL,
  status TEXT, catalyst_score REAL, min_score REAL, liquidity_note TEXT);
COMMIT;
