import os

ADMIN_USER_ID = int(os.getenv("ADMIN_USER_ID", "0"))
LOG_TIME = os.getenv("LOG_TIME", "false").strip().lower() in {
	"1",
	"true",
	"yes",
	"on",
}
