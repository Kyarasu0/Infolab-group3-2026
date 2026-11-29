-- テーブル定義（MySQL用）。main.py が起動時に自動で作るので、手で実行する必要はない（確認・共有用）

CREATE DATABASE IF NOT EXISTS typing CHARACTER SET utf8mb4;
USE typing;

-- 9. 休憩の記録（通知の前の休憩も含めて、すべて）
CREATE TABLE breaks (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	started_at DATETIME(3) NOT NULL, 
	ended_at DATETIME(3), 
	minutes FLOAT NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	kind VARCHAR(24) NOT NULL, 
	notification_id INTEGER, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_break_user_start UNIQUE (user_id, started_at)
);
CREATE INDEX ix_breaks_user_id ON breaks (user_id);
CREATE INDEX ix_breaks_started_at ON breaks (started_at);

-- 13. collect.py の出力の取り込みの記録
CREATE TABLE collect_uploads (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	filename VARCHAR(255) NOT NULL, 
	days JSON, 
	added INTEGER NOT NULL, 
	duplicates INTEGER NOT NULL, 
	meta JSON, 
	uploaded_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_collect_uploads_user_id ON collect_uploads (user_id);

-- 14. collect.py の5分ごとの特徴量
CREATE TABLE collect_windows (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	window_start DATETIME(3) NOT NULL, 
	window_end DATETIME(3) NOT NULL, 
	coverage FLOAT, 
	samples INTEGER NOT NULL, 
	n_events INTEGER, 
	speed FLOAT, 
	`values` JSON NOT NULL, 
	upload_id INTEGER NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_collect_window UNIQUE (user_id, window_start, samples)
);
CREATE INDEX ix_collect_windows_window_start ON collect_windows (window_start);
CREATE INDEX ix_collect_windows_user_id ON collect_windows (user_id);

-- 8. 機器の登録（どの人がどの Raspberry Pi を使うか）
CREATE TABLE devices (
	device_id VARCHAR(64) NOT NULL, 
	user_id VARCHAR(32) NOT NULL, 
	keyboard VARCHAR(64), 
	sensor_model VARCHAR(32), 
	sensor_position VARCHAR(64), 
	active BOOL NOT NULL, 
	note TEXT, 
	created_at DATETIME(3) NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (device_id)
);
CREATE INDEX ix_devices_user_id ON devices (user_id);

-- 2. 推定結果（AI → Backend）
CREATE TABLE estimates (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	estimated_at DATETIME(3) NOT NULL, 
	fatigue FLOAT NOT NULL, 
	stress FLOAT, 
	model VARCHAR(16) NOT NULL, 
	received_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_user_estimated UNIQUE (user_id, estimated_at)
);
CREATE INDEX ix_estimates_user_id ON estimates (user_id);
CREATE INDEX ix_estimates_estimated_at ON estimates (estimated_at);

-- 6. 通知の効果（通知のあとの実際の行動）
CREATE TABLE notification_outcomes (
	notification_id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	delivered_at DATETIME(3) NOT NULL, 
	outcome VARCHAR(16) NOT NULL, 
	final BOOL NOT NULL, 
	stop_after_sec FLOAT, 
	rest_minutes FLOAT, 
	resumed_at DATETIME(3), 
	evaluated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (notification_id)
);
CREATE INDEX ix_notification_outcomes_user_id ON notification_outcomes (user_id);

-- 3. 通知の記録
CREATE TABLE notifications (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	kind VARCHAR(16) NOT NULL, 
	status VARCHAR(16) NOT NULL, 
	fatigue FLOAT, 
	threshold FLOAT, 
	work_minutes FLOAT, 
	message TEXT, 
	decided_at DATETIME(3) NOT NULL, 
	delivered_at DATETIME(3), 
	feedback VARCHAR(16), 
	feedback_at DATETIME(3), 
	PRIMARY KEY (id)
);
CREATE INDEX ix_notifications_user_id ON notifications (user_id);

-- 5. 生データ（1秒分を1行に圧縮して保存）
CREATE TABLE raw_chunks (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	device_id VARCHAR(64) NOT NULL, 
	session_id VARCHAR(128) NOT NULL, 
	seq INTEGER NOT NULL, 
	first_index BIGINT NOT NULL, 
	start_time DATETIME(3) NOT NULL, 
	sample_rate_hz FLOAT NOT NULL, 
	range_g INTEGER NOT NULL, 
	count INTEGER NOT NULL, 
	fifo_overflow INTEGER NOT NULL, 
	data LONGBLOB NOT NULL, 
	received_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_session_seq UNIQUE (session_id, seq)
);
CREATE INDEX ix_raw_chunks_user_id ON raw_chunks (user_id);
CREATE INDEX ix_raw_chunks_start_time ON raw_chunks (start_time);
CREATE INDEX ix_raw_chunks_session_id ON raw_chunks (session_id);

-- 12. アンケートの答え（開始時・休憩時・終了時）
CREATE TABLE survey_responses (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	session_id INTEGER NOT NULL, 
	user_id VARCHAR(32) NOT NULL, 
	phase VARCHAR(8) NOT NULL, 
	answered_at DATETIME(3) NOT NULL, 
	answered_on VARCHAR(8) NOT NULL, 
	fatigue INTEGER NOT NULL, 
	stress INTEGER NOT NULL, 
	sleepiness INTEGER, 
	sleep_hours FLOAT, 
	reasons JSON, 
	reason_other TEXT, 
	self_break_count INTEGER, 
	self_break_minutes FLOAT, 
	nasa_tlx JSON, 
	memo TEXT, 
	break_id INTEGER, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_survey_responses_user_id ON survey_responses (user_id);
CREATE INDEX ix_survey_responses_session_id ON survey_responses (session_id);

-- 10. しきい値の変更の記録
CREATE TABLE threshold_changes (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	old_threshold FLOAT NOT NULL, 
	new_threshold FLOAT NOT NULL, 
	reason VARCHAR(24) NOT NULL, 
	notification_id INTEGER, 
	changed_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id)
);
CREATE INDEX ix_threshold_changes_user_id ON threshold_changes (user_id);

-- 1. 計測データ（10秒ごとの集計値）
CREATE TABLE typing_windows (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	device_id VARCHAR(32) NOT NULL, 
	started_at DATETIME(3) NOT NULL, 
	duration_sec FLOAT NOT NULL, 
	vib_per_sec FLOAT NOT NULL, 
	vib_count INTEGER, 
	magnitude FLOAT NOT NULL, 
	noise_level FLOAT NOT NULL, 
	spectral_centroid_hz FLOAT, 
	peak_freq_hz FLOAT, 
	extra JSON, 
	received_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_device_started UNIQUE (device_id, started_at)
);
CREATE INDEX ix_typing_windows_user_id ON typing_windows (user_id);
CREATE INDEX ix_typing_windows_started_at ON typing_windows (started_at);

-- 4. 人ごとの通知設定（しきい値）
CREATE TABLE user_settings (
	user_id VARCHAR(32) NOT NULL, 
	threshold FLOAT NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (user_id)
);

-- 7. 利用者の登録
CREATE TABLE users (
	user_id VARCHAR(32) NOT NULL, 
	display_name VARCHAR(64), 
	active BOOL NOT NULL, 
	note TEXT, 
	created_at DATETIME(3) NOT NULL, 
	updated_at DATETIME(3) NOT NULL, 
	PRIMARY KEY (user_id)
);

-- 11. 作業の記録（学習用アンケート）
CREATE TABLE work_sessions (
	id BIGINT NOT NULL AUTO_INCREMENT, 
	user_id VARCHAR(32) NOT NULL, 
	task_type VARCHAR(32) NOT NULL, 
	planned VARCHAR(32), 
	started_at DATETIME(3) NOT NULL, 
	ended_at DATETIME(3), 
	status VARCHAR(16) NOT NULL, 
	end_reason VARCHAR(16), 
	PRIMARY KEY (id)
);
CREATE INDEX ix_work_sessions_user_id ON work_sessions (user_id);
CREATE INDEX ix_work_sessions_started_at ON work_sessions (started_at);
