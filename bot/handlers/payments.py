import logging

from telegram import Update # type: ignore
from telegram.ext import ContextTypes # type: ignore

from bot.db.db import log_donation, extend_supporter
from bot.i18n.helpers import tr_user

logger = logging.getLogger(__name__)

INVOICE_OPTIONS = {
	"donate_10": 10,
	"donate_100": 100,
	"donate_300": 300,
	"donate_500": 500,
}


async def precheckout_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
	logger.info("Pre-checkout query received")

	query = update.pre_checkout_query
	if not query:
		return

	expected_amount = INVOICE_OPTIONS.get(query.invoice_payload)
	valid = (
		expected_amount is not None
		and query.currency == "XTR"
		and query.total_amount == expected_amount
	)
	await query.answer(
		ok=valid,
		error_message="Invalid invoice payload or amount" if not valid else None,
	)
	

async def successful_payment_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
	logger.info("Successful payment received")
	if not update.message or not update.message.successful_payment:
		return

	payment = update.message.successful_payment
	stars = payment.total_amount
	if (
		payment.invoice_payload not in INVOICE_OPTIONS
		or payment.currency != "XTR"
		or payment.total_amount != INVOICE_OPTIONS[payment.invoice_payload]
	):
		logger.warning("[payment] rejected mismatched successful payment")
		await update.message.reply_text("Payment rejected: invalid invoice.")
		return

	user_id = update.effective_user.id

	created = log_donation(
		user_id=user_id,
		amount=stars,
		currency="XTR",
		amount_display=float(stars),
		provider="telegram_stars",
		payload=payment.invoice_payload,
		telegram_charge_id=payment.telegram_payment_charge_id,
		provider_charge_id=payment.provider_payment_charge_id,
		status="success",
	)

	if created:
		days = stars // 10
		if days > 0:
			extend_supporter(user_id, days)

	await update.message.reply_text(
		tr_user(user_id, "donation_thanks", stars=stars)
	)
