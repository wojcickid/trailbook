BEGIN TRANSACTION;
CREATE TABLE activities (
                        id                INTEGER PRIMARY KEY,
                        name              TEXT NOT NULL,
                        sport_type        TEXT NOT NULL,
                        start_date        TEXT NOT NULL,   -- UTC, ISO 8601
                        start_date_local  TEXT NOT NULL,   -- athlete's local time, no offset
                        distance          REAL NOT NULL,   -- metres
                        moving_time       INTEGER NOT NULL, -- seconds
                        elapsed_time      INTEGER NOT NULL, -- seconds
                        elevation_gain    REAL NOT NULL,   -- metres
                        average_speed     REAL,            -- m/s
                        average_heartrate REAL,
                        max_heartrate     REAL,
                        summary_polyline  TEXT,
                        gear_id           TEXT,
                        source            TEXT NOT NULL,   -- 'strava' or 'demo'
                        raw               TEXT             -- original API payload, for future features
                    );
INSERT INTO "activities" VALUES(9000000000,'Evening run','Run','2025-12-23T17:55:00Z','2025-12-23T18:55:00',8339.3,2792,2875,50.0,2.987,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000001,'Evening run','Run','2025-12-25T17:05:00Z','2025-12-25T18:05:00',7190.7,2473,2547,43.1,2.908,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000002,'parkrun','Run','2025-12-27T08:00:00Z','2025-12-27T09:00:00',5000.0,1384,1425,22.0,3.613,168.0,186.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000003,'Long trail run','TrailRun','2025-12-28T06:45:00Z','2025-12-28T07:45:00',22539.3,8231,8477,788.9,2.738,145.0,163.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000004,'Evening run','Run','2025-12-30T17:30:00Z','2025-12-30T18:30:00',7958.0,2764,2846,47.7,2.879,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000005,'Bike commute','Ride','2025-12-31T18:00:00Z','2025-12-31T19:00:00',29358.2,4110,4233,90.0,7.143,120.0,138.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000006,'Evening run','Run','2026-01-01T17:25:00Z','2026-01-01T18:25:00',7580.3,2543,2619,45.5,2.981,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000007,'Evening run','Run','2026-01-08T17:15:00Z','2026-01-08T18:15:00',7274.9,2443,2516,43.6,2.978,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000008,'Long run','Run','2026-01-11T06:10:00Z','2026-01-11T07:10:00',21440.9,7500,7725,171.5,2.859,145.0,163.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000009,'Evening run','Run','2026-01-13T17:50:00Z','2026-01-13T18:50:00',12619.9,4107,4230,75.7,3.073,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000010,'Evening run','Run','2026-01-15T17:20:00Z','2026-01-15T18:20:00',9773.6,3231,3327,58.6,3.025,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000011,'parkrun','Run','2026-01-17T08:00:00Z','2026-01-17T09:00:00',5000.0,1332,1371,22.0,3.754,168.0,186.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000012,'Long trail run','TrailRun','2026-01-18T06:00:00Z','2026-01-18T07:00:00',25312.0,9158,9432,885.9,2.764,145.0,163.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000013,'Evening run','Run','2026-01-20T17:45:00Z','2026-01-20T18:45:00',12478.8,4054,4175,74.9,3.078,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000014,'Evening run','Run','2026-01-22T17:35:00Z','2026-01-22T18:35:00',12487.3,4104,4227,74.9,3.043,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000015,'Long run','Run','2026-01-25T06:25:00Z','2026-01-25T07:25:00',21141.2,7072,7284,169.1,2.989,145.0,163.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000016,'Evening run','Run','2026-01-27T17:00:00Z','2026-01-27T18:00:00',7545.5,2508,2583,45.3,3.009,142.0,160.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000017,'Bike commute','Ride','2026-01-28T18:00:00Z','2026-01-28T19:00:00',17399.7,2435,2508,90.0,7.146,120.0,138.0,NULL,NULL,'demo',NULL);
INSERT INTO "activities" VALUES(9000000018,'Evening run','Run','2026-01-29T17:45:00Z','2026-01-29T18:45:00',9308.6,3023,3113,55.9,3.079,142.0,160.0,NULL,NULL,'demo',NULL);
CREATE TABLE settings (
                        key   TEXT PRIMARY KEY,
                        value TEXT NOT NULL
                    );
INSERT INTO "settings" VALUES('mode','"archive"');
INSERT INTO "settings" VALUES('language','"pl"');
CREATE INDEX idx_activities_start ON activities(start_date_local);
COMMIT;
PRAGMA user_version=1;
