CREATE TABLE alertasilente.room_hands (room TEXT NOT NULL, username TEXT NOT NULL, position BIGINT GENERATED ALWAYS AS IDENTITY, PRIMARY KEY(room,username));
CREATE INDEX room_hands_order ON alertasilente.room_hands(room,position);
CREATE TABLE alertasilente.room_failures (username TEXT NOT NULL, ts DOUBLE PRECISION NOT NULL);
CREATE INDEX room_failures_user_ts ON alertasilente.room_failures(username,ts);
CREATE TABLE alertasilente.room_events (id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY, room TEXT NOT NULL, payload JSONB NOT NULL, ts DOUBLE PRECISION NOT NULL);
CREATE INDEX room_events_room_id ON alertasilente.room_events(room,id);
INSERT INTO alertasilente.schema_migrations(version) VALUES (2);
