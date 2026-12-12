import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Optional
from datetime import timedelta
from bot.utils.time import utc_now, utc_now_iso, utc_today_iso, parse_iso_datetime


DB_PATH = Path(os.getenv("DB_PATH", "/storage/db/bot.sqlite3"))


# --------------------------------------------------
# Connection
# --------------------------------------------------
@contextmanager
def get_conn():
	DB_PATH.parent.mkdir(parents=True, exist_ok=True)
	conn = sqlite3.connect(
		DB_PATH,
		check_same_thread=False,
		timeout=5.0,
	)
	conn.execute("PRAGMA foreign_keys = ON;")
	conn.execute("PRAGMA busy_timeout = 5000;")
	try:
		yield conn
	except Exception:
		conn.rollback()
		raise
	finally:
		conn.close()



# --------------------------------------------------
# Init DB
# --------------------------------------------------
def init_db():
	if os.getenv("RESET_DB_ON_START", "false").lower() == "true":
		if DB_PATH.exists():
			DB_PATH.unlink()
			print("Database reset on start.")
			
	with get_conn() as conn:
		# --- plans ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS plans (
				plan_id INTEGER PRIMARY KEY,
			
				name TEXT NOT NULL,
			
				daily_limit INTEGER NOT NULL,
				max_subscriptions INTEGER NOT NULL DEFAULT 0,

				priority INTEGER DEFAULT 0,
				description TEXT,
				price_stars INTEGER
			)
		""")

		# --- users ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS users (
				user_id INTEGER PRIMARY KEY,

				username TEXT,
				first_name TEXT,
				last_name TEXT,
			
				language TEXT DEFAULT 'en',

				registered_at TEXT NOT NULL,
				last_seen TEXT NOT NULL,

				plan_id INTEGER NOT NULL DEFAULT 0,
				plan_expires_at TEXT,

				supporter_level INTEGER DEFAULT 0,
				supporter_expires_at TEXT,

				downloads_count INTEGER DEFAULT 0,
				last_video_at TEXT,

				FOREIGN KEY (plan_id) REFERENCES plans(plan_id)
			)
		""")

		# --- downloads ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS downloads (
				id INTEGER PRIMARY KEY AUTOINCREMENT,

				user_id INTEGER NOT NULL,

				video_url TEXT NOT NULL,
				video_id TEXT,
				video_title TEXT,

				duration_seconds INTEGER,

				chosen_bitrate INTEGER,
				estimated_size_mb REAL,
				real_size_mb REAL,

				processing_mode TEXT,
				-- fast_mode | slow_mode
				processing_time_ms INTEGER,

				delivery_method TEXT NOT NULL,
				-- telegram | telegram_split | link | failed

				file_path TEXT,
				download_url TEXT,

				fallback_reason TEXT,
				-- too_large | long_video | timeout | NULL

				status TEXT NOT NULL,
				-- success | failed

				error_message TEXT,

				created_at TEXT NOT NULL,

				FOREIGN KEY (user_id) REFERENCES users(user_id)
			)
		""")

		# --- donations ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS donations (
				id INTEGER PRIMARY KEY AUTOINCREMENT,

				user_id INTEGER NOT NULL,

				provider TEXT NOT NULL,
				-- telegram_stars | ton | stripe | crypto_manual

				amount INTEGER NOT NULL,
				-- stars OR nanoTON (⚠️ important!)

				currency TEXT NOT NULL,
				-- XTR | TON | USD | EUR

				amount_display REAL,
				-- 1.25 TON, 4.99 USD (for UI)

				tx_hash TEXT,
				-- TON tx hash or external ref

				payload TEXT,

				telegram_charge_id TEXT,
				provider_charge_id TEXT,

				status TEXT NOT NULL DEFAULT 'success',
				-- success | pending | failed

				created_at TEXT NOT NULL,

				FOREIGN KEY (user_id) REFERENCES users(user_id)
			);
		""")

		# --- subscriptions ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS subscriptions (
				id INTEGER PRIMARY KEY AUTOINCREMENT,

				user_id INTEGER NOT NULL,

				channel_id TEXT NOT NULL,
				channel_title TEXT,

				is_active INTEGER NOT NULL DEFAULT 0,

				last_video_id TEXT,
				last_checked_at TEXT,

				created_at TEXT NOT NULL,

				FOREIGN KEY (user_id) REFERENCES users(user_id),
				UNIQUE (user_id, channel_id)
			);
		""")			
		
		# --- youtube_errors ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS youtube_errors (
				id INTEGER PRIMARY KEY AUTOINCREMENT,

				video_url TEXT,
				video_id TEXT,			   

				ua_profile TEXT,
				-- desktop | android | ios | etc.

				error_type TEXT NOT NULL,
				-- 403 | 429 | 500 | 503 | sabr | unavailable | live | too_long | fetch_info | unknown
				error_message TEXT,

				created_at TEXT NOT NULL
			)
		""")

		# --- download reservations ---
		conn.execute("""
			CREATE TABLE IF NOT EXISTS download_reservations (
				id INTEGER PRIMARY KEY AUTOINCREMENT,
				user_id INTEGER NOT NULL,
				video_url TEXT NOT NULL,
				created_at TEXT NOT NULL,
				UNIQUE (user_id, video_url),
				FOREIGN KEY (user_id) REFERENCES users(user_id)
			)
		""")

		conn.execute("""
			CREATE TABLE IF NOT EXISTS network_route_preferences (
				service TEXT PRIMARY KEY CHECK (service IN ('telegram', 'youtube')),
				route_key TEXT NOT NULL,
				updated_at TEXT NOT NULL
			)
		""")

		# --- Indexes ---
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_youtube_errors_type_date
			ON youtube_errors (error_type, created_at)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_youtube_errors_created_at
			ON youtube_errors(created_at);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_youtube_errors_type_time
			ON youtube_errors(error_type, created_at);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_youtube_errors_ua_time
			ON youtube_errors(ua_profile, created_at);		
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_downloads_created_at
			ON downloads (created_at)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_downloads_user_id
			ON downloads (user_id)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_downloads_status
			ON downloads (status)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_users_registered_at
			ON users (registered_at)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_users_last_seen
			ON users (last_seen)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_users_downloads_count
			ON users (downloads_count)
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_users_plan
			ON users (plan_id);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_users_plan_expires
			ON users (plan_expires_at);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_subscriptions_user_id
			ON subscriptions (user_id);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_subscriptions_channel_id
			ON subscriptions (channel_id);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_subscriptions_is_active
			ON subscriptions (is_active);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_donations_user_id
			ON donations (user_id);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_donations_created_at
			ON donations (created_at);
		""")
		conn.execute("""
			CREATE INDEX IF NOT EXISTS idx_donations_provider_created_at
			ON donations (provider, created_at);
		""")
		conn.execute("""
			CREATE UNIQUE INDEX IF NOT EXISTS idx_donations_telegram_charge_id
			ON donations(telegram_charge_id)
			WHERE telegram_charge_id IS NOT NULL;
		""")

		conn.commit()
		
		# Seed plans
		seed_plans(conn)


def get_last_successful_route(service: str) -> Optional[str]:
	if service not in {"telegram", "youtube"}:
		raise ValueError("service must be one of: telegram, youtube")

	with get_conn() as conn:
		row = conn.execute(
			"SELECT route_key FROM network_route_preferences WHERE service = ?",
			(service,),
		).fetchone()
		return row[0] if row else None


def set_last_successful_route(service: str, route_key: str) -> None:
	if service not in {"telegram", "youtube"}:
		raise ValueError("service must be one of: telegram, youtube")
	if not route_key:
		raise ValueError("route_key must not be empty")

	with get_conn() as conn:
		conn.execute("""
			INSERT INTO network_route_preferences (service, route_key, updated_at)
			VALUES (?, ?, ?)
			ON CONFLICT(service) DO UPDATE SET
				route_key = excluded.route_key,
				updated_at = excluded.updated_at
		""", (service, route_key, utc_now_iso()))
		conn.commit()



# --------------------------------------------------
# Seed plans    
# --------------------------------------------------
def seed_plans(conn):
	plans = [
		{
			"plan_id": 0,
			"name": "free",
			"daily_limit": 20,
			"max_subscriptions": 1,
			"priority": 0,
			"description": "Free plan",
			"price_stars": None,
		},
		{
			"plan_id": 1,
			"name": "pro",
			"daily_limit": 50,
			"max_subscriptions": 10,
			"priority": 10,
			"description": "Pro plan",
			"price_stars": 499,
		},
		{
			"plan_id": 2,
			"name": "premium",
			"daily_limit": 999999,  # unlimited
			"max_subscriptions": 0, # unlimited
			"priority": 100,
			"description": "Premium plan",
			"price_stars": 999,
		},
	]

	for p in plans:
		cur = conn.execute(
			"SELECT plan_id FROM plans WHERE plan_id = ?",
			(p["plan_id"],)
		)
		if cur.fetchone() is None:
			conn.execute("""
				INSERT INTO plans (
					plan_id,
					name,
					daily_limit,
					max_subscriptions,
					priority,
					description,
					price_stars
				)
				VALUES (?, ?, ?, ?, ?, ?, ?)
			""", (
				p["plan_id"],
				p["name"],
				p["daily_limit"],
				p["max_subscriptions"],
				p["priority"],
				p["description"],
				p["price_stars"],
			))

	conn.commit()



# --------------------------------------------------
# Users
# --------------------------------------------------
def register_user(user) -> bool:
	now = utc_now_iso()

	with get_conn() as conn:
		cur = conn.execute(
			"SELECT user_id FROM users WHERE user_id = ?",
			(user.id,)
		)
		if cur.fetchone() is None:
			conn.execute("""
				INSERT INTO users (
					user_id,
					username,
					first_name,
					last_name,
					registered_at,
					last_seen,
					downloads_count,
					last_video_at,
					plan_id
				)
				VALUES (?, ?, ?, ?, ?, ?, 0, NULL, 0)
			""", (
				user.id,
				user.username,
				user.first_name,
				user.last_name,
				now,
				now,
			))
			conn.commit()
			return True
		else:
			conn.execute("""
				UPDATE users
				SET
					username = ?,
					first_name = ?,
					last_name = ?,
					last_seen = ?
				WHERE user_id = ?
			""", (
				user.username,
				user.first_name,
				user.last_name,
				now,
				user.id,
			))
		conn.commit()
		return False
	
# def is_user_registered(user_id: int) -> bool:
# 	with get_conn() as conn:
# 		cur = conn.execute(
# 			"SELECT user_id FROM users WHERE user_id = ?",
# 			(user_id,)
# 		)
# 		return cur.fetchone() is not None	

def set_user_language(user_id: int, lang: str):
	with get_conn() as conn:
		conn.execute(
			"UPDATE users SET language = ? WHERE user_id = ?",
			(lang, user_id)
		)
		conn.commit()


def get_user_language(user_id: int) -> str:
	with get_conn() as conn:
		cur = conn.execute(
			"SELECT language FROM users WHERE user_id = ?",
			(user_id,)
		)
		row = cur.fetchone()
		return row[0] if row and row[0] else "en"


def get_total_users() -> int:
	with get_conn() as conn:
		cur = conn.execute("SELECT COUNT(*) FROM users")
		return cur.fetchone()[0]


def get_users() -> list[dict]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				user_id,
				username,
				first_name,
				last_name,
				language,					 
				registered_at,
				last_seen,
				downloads_count,
				last_video_at
			FROM users
		""")
		rows = cur.fetchall()
		users = []
		for row in rows:
			users.append({
				"user_id": row[0],
				"username": row[1],
				"first_name": row[2],
				"last_name": row[3],
				"language": row[4],
				"registered_at": row[5],
				"last_seen": row[6],
				"downloads_count": row[7],
				"last_video_at": row[8],
			})
		return users


def get_total_new_users_today() -> int:
	now = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM users
			WHERE DATE(registered_at) = ?
		""", (now,))
		return cur.fetchone()[0]
	

def get_total_active_users_today() -> int:
	now = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM users
			WHERE DATE(last_seen) = ?
		""", (now,))
		return cur.fetchone()[0]
# def get_total_users_week() -> int:
# 	now = utc_today_iso()
# 	with get_conn() as conn:
# 		cur = conn.execute("""
# 			SELECT COUNT(*)
# 			FROM users
# 			WHERE DATE(registered_at) >= DATE(?, '-7 days')
# 		""", (now,))
# 		return cur.fetchone()[0]


def get_top_users(limit: int = 10) -> list[dict]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				user_id,
				username,
				first_name,
				last_name,
				downloads_count
			FROM users
			ORDER BY downloads_count DESC
			LIMIT ?
		""", (limit,))
		rows = cur.fetchall()
		users = []
		for row in rows:
			users.append({
				"user_id": row[0],
				"username": row[1],
				"first_name": row[2],
				"last_name": row[3],
				"downloads_count": row[4],
			})
		return users
	

def get_top_users_today(limit: int = 10) -> list[dict]:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				u.user_id,
				u.username,
				u.first_name,
				u.last_name,
				COUNT(d.id) AS downloads_count
			FROM users u
			JOIN downloads d ON u.user_id = d.user_id
			WHERE d.status = 'success'
				AND DATE(d.created_at) = ?
			GROUP BY u.user_id
			ORDER BY downloads_count DESC
			LIMIT ?
		""", (today, limit))
		rows = cur.fetchall()
		users = []
		for row in rows:
			users.append({
				"user_id": row[0],
				"username": row[1],
				"first_name": row[2],
				"last_name": row[3],
				"downloads_count": row[4],
			})
		return users



# --------------------------------------------------
# User plan management
# --------------------------------------------------
def get_user_downloads_today(user_id: int, conn=None) -> int:
	if conn is None:
		with get_conn() as conn:
			return get_user_downloads_today(user_id, conn)

	today = utc_today_iso()
	cur = conn.execute("""
		SELECT COUNT(*)
		FROM downloads
		WHERE user_id = ?
			AND status = 'success'
			AND DATE(created_at) = ?
	""", (user_id, today))
	return cur.fetchone()[0]


def _normalize_user_plan_if_needed(conn, user_id: int) -> None:
	"""
	Normalize user plan if expired.
	Uses caller transaction (do not commit here).
	"""	
	now = utc_now_iso()
	conn.execute("""
		UPDATE users
		SET
			plan_id = 0,
			plan_expires_at = NULL
		WHERE user_id = ?
			AND plan_expires_at IS NOT NULL
			AND plan_expires_at < ?
	""", (user_id, now))


def can_user_download(user_id: int) -> tuple[bool, int, int, str]:
	with get_conn() as conn:
		# _normalize_user_registration_if_needed(conn, user_id)
		_normalize_user_plan_if_needed(conn, user_id)

		cur = conn.execute("""
			SELECT
				p.daily_limit,
				p.name
			FROM users u
			JOIN plans p ON u.plan_id = p.plan_id
			WHERE user_id = ?
		""", (user_id,))
		row = cur.fetchone()

		if not row:
			return False, 0, 0, "unknown"

		daily_limit, plan = row
		used_today = get_user_downloads_today(user_id, conn)

		return used_today < daily_limit, used_today, daily_limit, plan


def reserve_download_slot(
	user_id: int,
	video_url: str,
) -> tuple[bool, int, int, str]:
	with get_conn() as conn:
		conn.execute("BEGIN IMMEDIATE")
		_normalize_user_plan_if_needed(conn, user_id)

		cur = conn.execute("""
			SELECT
				p.daily_limit,
				p.name
			FROM users u
			JOIN plans p ON u.plan_id = p.plan_id
			WHERE u.user_id = ?
		""", (user_id,))
		row = cur.fetchone()

		if not row:
			conn.rollback()
			return False, 0, 0, "unknown"

		daily_limit, plan = row
		today = utc_today_iso()

		cur = conn.execute("""
			SELECT COUNT(*)
			FROM downloads
			WHERE user_id = ?
				AND status = 'success'
				AND DATE(created_at) = ?
		""", (user_id, today))
		successful_today = cur.fetchone()[0]

		cur = conn.execute("""
			SELECT COUNT(*)
			FROM download_reservations r
			WHERE r.user_id = ?
				AND DATE(r.created_at) = ?
				AND NOT EXISTS (
					SELECT 1
					FROM downloads d
					WHERE d.user_id = r.user_id
						AND d.video_url = r.video_url
						AND d.status = 'success'
						AND DATE(d.created_at) = ?
				)
		""", (user_id, today, today))
		reserved_today = cur.fetchone()[0]
		used_today = successful_today + reserved_today

		if used_today >= daily_limit:
			conn.rollback()
			return False, used_today, daily_limit, plan

		cursor = conn.execute("""
			INSERT OR IGNORE INTO download_reservations (
				user_id,
				video_url,
				created_at
			)
			VALUES (?, ?, ?)
		""", (user_id, video_url, utc_now_iso()))
		conn.commit()

		return True, used_today + (1 if cursor.rowcount else 0), daily_limit, plan


def clear_download_reservation(user_id: int, video_url: str) -> None:
	with get_conn() as conn:
		conn.execute("""
			DELETE FROM download_reservations
			WHERE user_id = ? AND video_url = ?
		""", (user_id, video_url))
		conn.commit()


def cleanup_stale_download_reservations() -> int:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			DELETE FROM download_reservations
			WHERE DATE(created_at) != ?
		""", (today,))
		conn.commit()
		return cur.rowcount
	

def can_user_subscribe(user_id: int) -> tuple[bool, int, int, str]:
	with get_conn() as conn:
		_normalize_user_plan_if_needed(conn, user_id)

		cur = conn.execute("""
			SELECT
				p.max_subscriptions,
				p.name
			FROM users u
			JOIN plans p ON u.plan_id = p.plan_id
			WHERE user_id = ?
		""", (user_id,))
		row = cur.fetchone()

		if not row:
			return False, 0, 0, "unknown"
		
		max_subscriptions, plan = row
		if max_subscriptions == 0:
			return True, 0, 0, plan  # unlimited
		
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM subscriptions
			WHERE user_id = ?
		""", (user_id,))
		current_subscriptions = cur.fetchone()[0]

		return current_subscriptions < max_subscriptions, current_subscriptions, max_subscriptions, plan



# --------------------------------------------------
# Downloads
# --------------------------------------------------
def increment_downloads(user_id: int) -> None:
	now = utc_now_iso()

	with get_conn() as conn:
		conn.execute("""
			UPDATE users
			SET
				downloads_count = downloads_count + 1,
				last_video_at = ?
			WHERE user_id = ?
		""", (now, user_id))
		conn.commit()


def log_download(
	user_id: int,

	video_url: str,
	video_id: Optional[str],
	video_title: Optional[str],

	duration_seconds: Optional[int],

	chosen_bitrate: Optional[int],
	estimated_size_mb: Optional[float],
	real_size_mb: Optional[float],

	processing_mode: Optional[str],
	processing_time_ms: Optional[int],

	delivery_method: str,

	status: str,

	file_path: Optional[str] = None,
	download_url: Optional[str] = None,

	fallback_reason: Optional[str] = None,

	error_message: Optional[str] = None,
) -> None:
	with get_conn() as conn:
		conn.execute("""
			INSERT INTO downloads (
				user_id,
				video_url,
				video_id,
				video_title,
				duration_seconds,
				chosen_bitrate,
				estimated_size_mb,
				real_size_mb,
				processing_mode,
				processing_time_ms,
				delivery_method,
				status,
				file_path,
				download_url,
				fallback_reason,
				error_message,
				created_at
			)
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		""", (
			user_id,
			video_url,
			video_id,
			video_title,
			duration_seconds,
			chosen_bitrate,
			estimated_size_mb,
			real_size_mb,
			processing_mode,
			processing_time_ms,
			delivery_method,
			status,
			file_path,
			download_url,
			fallback_reason,
			error_message,
			utc_now_iso(),
		))
		conn.commit()


def get_total_downloads(success_only: bool = True) -> int:
	with get_conn() as conn:
		if success_only:
			cur = conn.execute("SELECT COUNT(*) FROM downloads WHERE status = 'success'")
		else:
			cur = conn.execute("SELECT COUNT(*) FROM downloads")
		return cur.fetchone()[0]
	

def get_total_downloads_today() -> int:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM downloads
			WHERE DATE(created_at) = ?
		""", (utc_today_iso(),))
		return cur.fetchone()[0]
	

# def get_total_downloads_week() -> int:
# 	with get_conn() as conn:
# 		cur = conn.execute("""
# 			SELECT COUNT(*)
# 			FROM downloads
# 			WHERE DATE(created_at) >= DATE(?, '-7 days')
# 		""", (utc_today_iso(),))
# 		return cur.fetchone()[0]
	

def get_downloads_per_user(user_id: int) -> int:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM downloads
			WHERE user_id = ?
		""", (user_id,))
		return cur.fetchone()[0]
	

def get_downloads_by_delivery_methods() -> dict[str, int]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				delivery_method,
				COUNT(*) as count
			FROM downloads
			GROUP BY delivery_method
		""")
		rows = cur.fetchall()
		methods = {}
		for row in rows:
			methods[row[0]] = row[1]
		return methods	


def get_total_failures() -> int:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM downloads
			WHERE status = 'failed'
		""")
		return cur.fetchone()[0]

def get_total_failures_today() -> int:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM downloads
			WHERE status = 'failed'
				AND DATE(created_at) = ?
		""", (today,))
		return cur.fetchone()[0]

def get_failure_rate() -> Optional[float]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_count,
				COUNT(*) as total_count
			FROM downloads
		""")
		row = cur.fetchone()
		failed_count = row[0]
		total_count = row[1]

		if total_count == 0:
			return None
		else:
			return (failed_count / total_count) * 100.0

def get_failure_rate_today() -> Optional[float]:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				SUM(CASE WHEN status = 'failed' THEN 1 ELSE 0 END) as failed_count,
				COUNT(*) as total_count
			FROM downloads
			WHERE DATE(created_at) = ?
		""", (today,))
		row = cur.fetchone()
		failed_count = row[0]
		total_count = row[1]

		if total_count == 0:
			return None
		else:
			return (failed_count / total_count) * 100.0



# --------------------------------------------------
# Donations
# --------------------------------------------------
def log_donation(
	user_id: int,
	amount: int,
	currency: str = "XTR",
	amount_display: Optional[float] = None,
	tx_hash: Optional[str] = None,
	provider: str = "telegram_stars",
	payload: str | None = None,
	telegram_charge_id: str | None = None,
	provider_charge_id: str | None = None,
	status: str = "success",
) -> bool:
	now = utc_now_iso()

	with get_conn() as conn:
		if telegram_charge_id:
			cursor = conn.execute(
				"""
				SELECT 1 FROM donations
				WHERE telegram_charge_id = ?
				LIMIT 1
				""",
				(telegram_charge_id,),
			)
			if cursor.fetchone():
				return False

		try:
			conn.execute("""
			INSERT INTO donations (
				user_id,
				provider,
				amount,
				currency,
				amount_display,
				tx_hash,
				payload,
				telegram_charge_id,
				provider_charge_id,
				status,			   
				created_at
			)
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
		""", (
			user_id,
			provider,
			amount,
			currency,
			amount_display,
			tx_hash,
			payload,
			telegram_charge_id,
			provider_charge_id,
			status,				
			now,
			))
		except sqlite3.IntegrityError:
			conn.rollback()
			return False

		conn.commit()
		return True
		

def extend_supporter(user_id: int, days: float) -> None:
	now = utc_now_iso()

	with get_conn() as conn:
		cur = conn.execute(
			"SELECT supporter_expires_at FROM users WHERE user_id = ?",
			(user_id,)
		)
		row = cur.fetchone()

		if row and row[0]:
			current_expires_at = parse_iso_datetime(row[0])
			if current_expires_at > parse_iso_datetime(now):
				new_expires_at = current_expires_at + timedelta(days=days)
			else:
				new_expires_at = parse_iso_datetime(now) + timedelta(days=days)
		else:
			new_expires_at = parse_iso_datetime(now) + timedelta(days=days)

		conn.execute("""
			UPDATE users
			SET supporter_expires_at = ?
			WHERE user_id = ?
		""", (
			new_expires_at.isoformat(),
			user_id,
		))
		conn.commit()        


def is_supporter(user_id: int) -> bool:
	now = utc_now_iso()

	with get_conn() as conn:
		cur = conn.execute("""
			SELECT 1
			FROM users
			WHERE user_id = ?
				AND supporter_expires_at IS NOT NULL
				AND supporter_expires_at >= ?
		""", (user_id, now))
		return cur.fetchone() is not None
	

def supporter_expires_at(user_id: int) -> Optional[str]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT supporter_expires_at
			FROM users
			WHERE user_id = ?
		""", (user_id,))
		row = cur.fetchone()
		return row[0] if row else None
	

def get_total_donations() -> int:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT SUM(amount)
			FROM donations
			WHERE status = 'success'
		""")
		result = cur.fetchone()[0]
		return result if result is not None else 0    
	

def get_total_donations_today() -> int:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT SUM(amount)
			FROM donations
			WHERE status = 'success'
				AND DATE(created_at) = ?
		""", (today,))
		result = cur.fetchone()[0]
		return result if result is not None else 0
	

def get_top_donators(limit: int = 10) -> list[dict]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				u.user_id,
				u.username,
				u.first_name,
				u.last_name,
				SUM(d.amount) AS total_donated
			FROM users u
			JOIN donations d ON u.user_id = d.user_id
			WHERE d.status = 'success'
			GROUP BY u.user_id
			ORDER BY total_donated DESC
			LIMIT ?
		""", (limit,))
		rows = cur.fetchall()
		donators = []
		for row in rows:
			donators.append({
				"user_id": row[0],
				"username": row[1],
				"first_name": row[2],
				"last_name": row[3],
				"total_donated": row[4],
			})
		return donators
	

def get_top_donators_today(limit: int = 10) -> list[dict]:
	today = utc_today_iso()
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				u.user_id,
				u.username,
				u.first_name,
				u.last_name,
				SUM(d.amount) AS total_donated
			FROM users u
			JOIN donations d ON u.user_id = d.user_id
			WHERE d.status = 'success'
				AND DATE(d.created_at) = ?
			GROUP BY u.user_id
			ORDER BY total_donated DESC
			LIMIT ?
		""", (today, limit))
		rows = cur.fetchall()
		donators = []
		for row in rows:
			donators.append({
				"user_id": row[0],
				"username": row[1],
				"first_name": row[2],
				"last_name": row[3],
				"total_donated": row[4],
			})
		return donators
	


# --------------------------------------------------
# System stats
# --------------------------------------------------
def get_avg_duration_seconds() -> Optional[float]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT AVG(duration_seconds)
			FROM downloads
			WHERE status = 'success' 
			AND duration_seconds IS NOT NULL
		""")
		result = cur.fetchone()[0]
		return result if result is not None else None


def get_avg_real_size() -> Optional[float]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT AVG(real_size_mb)
			FROM downloads
			WHERE real_size_mb IS NOT NULL
		""")
		result = cur.fetchone()[0]
		return result if result is not None else None		
	
def get_avg_processing_time() -> Optional[float]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT AVG(processing_time_ms)
			FROM downloads
			WHERE status = 'success' 
			AND processing_time_ms IS NOT NULL
		""")
		result = cur.fetchone()[0]
		return result if result is not None else None
	
def get_latency_stats() -> dict[str, Optional[float]]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				processing_mode,
				COUNT(*) AS cnt,
				AVG(processing_time_ms) AS avg_ms
			FROM downloads
			WHERE status = 'success'
			AND processing_mode IS NOT NULL
			AND processing_time_ms IS NOT NULL
			GROUP BY processing_mode;
		""")
		rows = cur.fetchall()
		stats = {}
		for row in rows:
			mode = row[0]
			count = row[1]
			avg_ms = row[2]
			stats[mode] = {
				"count": count,
				"avg_processing_time_ms": avg_ms
			}
		return stats

def get_last_successful_download_at():
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT created_at
			FROM downloads
			WHERE status = 'success'
			ORDER BY created_at DESC
			LIMIT 1
		""")
		row = cur.fetchone()
		return row[0] if row else None



# --------------------------------------------------
# Errors
# --------------------------------------------------
def log_youtube_error(
	error_type: str,
	video_url: Optional[str] = None,
	video_id: Optional[str] = None,
	ua_profile: Optional[str] = None,
	error_message: Optional[str] = None,
) -> None:
	with get_conn() as conn:
		conn.execute("""
			INSERT INTO youtube_errors (
				error_type,
				video_url,
				video_id,
				ua_profile,
				error_message,
				created_at
			)
			VALUES (?, ?, ?, ?, ?, ?)
		""", (
			error_type,
			video_url,
			video_id,
			ua_profile,
			error_message,
			utc_now_iso()
		))
		conn.commit()	


def count_today_youtube_errors(error_type: str | None = None) -> int:
	today = utc_today_iso()

	with get_conn() as conn:
		if error_type:
			cur = conn.execute("""
				SELECT COUNT(*)
				FROM youtube_errors
				WHERE DATE(created_at) = ?
					AND error_type = ?
			""", (today, error_type))
		else:
			cur = conn.execute("""
				SELECT COUNT(*)
				FROM youtube_errors
				WHERE DATE(created_at) = ?
			""", (today,))

		return cur.fetchone()[0]


def get_youtube_errors_today(error_type: str) -> list[dict]:
	today = utc_today_iso()

	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				id,
				error_type,
				video_url,
				video_id,
				created_at
			FROM youtube_errors
			WHERE error_type = ?
			AND DATE(created_at) = ?
		""", (error_type, today))
		rows = cur.fetchall()

		errors = []
		for row in rows:
			errors.append({
				"id": row[0],
				"error_type": row[1],
				"video_url": row[2],
				"video_id": row[3],
				"created_at": row[4],
			})
		return errors


def get_total_youtube_errors() -> int:
	with get_conn() as conn:
		cur = conn.execute("SELECT COUNT(*) FROM youtube_errors")
		return cur.fetchone()[0]	


def get_total_youtube_errors_today() -> int:
	today = utc_today_iso()

	with get_conn() as conn:
		cur = conn.execute("""
			SELECT COUNT(*)
			FROM youtube_errors
			WHERE DATE(created_at) = ?
		""", (today,))
		return cur.fetchone()[0]


def get_youtube_errors_by_type() -> dict[str, int]:
	with get_conn() as conn:
		cur = conn.execute("""
			SELECT
				error_type,
				COUNT(*) as count
			FROM youtube_errors
			GROUP BY error_type
		""")
		rows = cur.fetchall()
		errors = {}
		for row in rows:
			errors[row[0]] = row[1]
		return errors
	

def get_failed_downloads_last_24h() -> list[dict]:
	with get_conn() as conn:
		cutoff = (utc_now() - timedelta(days=1)).isoformat()
		cur = conn.execute("""
			SELECT
				error_message,
				COUNT(*) as cnt
			FROM downloads
			WHERE status = 'failed'
				AND created_at >= ?
				AND error_message IS NOT NULL
			GROUP BY error_message
			ORDER BY cnt DESC
		""", (cutoff,))
		return [{"error": r[0], "count": r[1]} for r in cur.fetchall()]

def count_youtube_errors_last_minutes(error_type: list[str], minutes: int) -> int:
	with get_conn() as conn:
		placeholders = ','.join('?' for _ in error_type)
		cutoff = (utc_now() - timedelta(minutes=minutes)).isoformat()
		query = f"""
			SELECT COUNT(*)
			FROM youtube_errors
			WHERE error_type IN ({placeholders})
				AND created_at >= ?
		"""
		cur = conn.execute(query, [*error_type, cutoff])
		return cur.fetchone()[0]
