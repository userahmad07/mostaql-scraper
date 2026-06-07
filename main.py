"""
main.py — Entry point. Runs the scraper on a schedule.

Usage:
    python main.py

The scraper will:
  1. Run once immediately on startup
  2. Then repeat every POLL_INTERVAL_MINUTES (default: 5 minutes)

Press Ctrl+C to stop.
"""

import logging
import sys
from datetime import datetime

from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.events import EVENT_JOB_ERROR

import config
import database
import scraper
import gemini_client
import emailer

# ─── Logging setup ────────────────────────────────────────────────────────────

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    datefmt="%Y-%m-%d %H:%M:%S",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("scraper.log", encoding="utf-8"),
    ],
)
logger = logging.getLogger(__name__)


# ─── Core scraper run ─────────────────────────────────────────────────────────

def run_scraper():
    """One full scrape cycle: fetch → score → email."""
    logger.info("=" * 60)
    logger.info(f"Scraper run started at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    logger.info("=" * 60)

    try:
        new_jobs = scraper.get_new_jobs()

        if not new_jobs:
            logger.info("No new jobs found this cycle.")
        else:
            logger.info(f"Processing {len(new_jobs)} new job(s)...")

        for job in new_jobs:
            job_id    = job.get("job_id", "unknown")
            job_title = job.get("job_title", "unknown")

            try:
                # ── Score the job ──────────────────────────────────────────
                logger.info(f"Evaluating: {job_title[:70]}")
                evaluation = gemini_client.evaluate_job(job)

                score        = evaluation.get("score", 0)
                should_apply = evaluation.get("should_apply", False)
                reasoning    = evaluation.get("score_reasoning", "")

                logger.info(
                    f"  Score: {score}/10 | Apply: {should_apply} | {reasoning}"
                )

                # ── Send email if good match ───────────────────────────────
                emailed = False
                if should_apply and score >= config.MIN_SCORE:
                    emailed = emailer.send_job_alert(job, evaluation)
                else:
                    logger.info(
                        f"  → Skipped (score {score} < threshold {config.MIN_SCORE}"
                        + (" or should_apply=False)" if not should_apply else ")")
                    )

                # ── Save to database ───────────────────────────────────────
                database.mark_seen(
                    job_id    = job_id,
                    job_title = job_title,
                    job_url   = job.get("job_url", ""),
                    score     = score,
                    emailed   = emailed,
                )

            except Exception as exc:
                logger.error(
                    f"Error processing job '{job_title}' ({job_id}): {exc}",
                    exc_info=True,
                )
                # Still mark as seen so we don't retry endlessly on broken jobs
                database.mark_seen(job_id, job_title, job.get("job_url", ""), 0, False)

        # ── Session cycle summary ──────────────────────────────────────────
        stats = database.get_stats()
        logger.info(
            f"Cycle complete. "
            f"New this run: {len(new_jobs)} | "
            f"Total seen: {stats['total_seen']} | "
            f"Total emailed: {stats['total_emailed']}"
        )

    except Exception as exc:
        # Top-level catch so the scheduler never dies
        logger.error(f"Scraper run failed unexpectedly: {exc}", exc_info=True)


# ─── Scheduler error handler ──────────────────────────────────────────────────

def _on_scheduler_error(event):
    if event.exception:
        logger.error(f"Scheduler job raised an exception: {event.exception}")


# ─── Entry point ──────────────────────────────────────────────────────────────

if __name__ == "__main__":

    # Validate config before doing anything else
    try:
        config.validate()
    except ValueError as e:
        print(e)
        sys.exit(1)

    # Initialise database
    database.init_db()

    logger.info("━" * 60)
    logger.info("  Mostaql Job Scraper — starting up")
    logger.info(f"  Poll interval : every {config.POLL_INTERVAL_MINUTES} minute(s)")
    logger.info(f"  Email threshold: score ≥ {config.MIN_SCORE}/10")
    logger.info(f"  Alerts sent to : {config.NOTIFY_EMAIL}")
    logger.info("━" * 60)

    # Run once immediately so you see results right away
    run_scraper()

    # Then schedule on interval
    scheduler = BlockingScheduler(timezone="Asia/Karachi")
    scheduler.add_listener(_on_scheduler_error, EVENT_JOB_ERROR)
    scheduler.add_job(
        run_scraper,
        trigger="interval",
        minutes=config.POLL_INTERVAL_MINUTES,
        id="mostaql_scraper",
        max_instances=1,        # Never overlap runs
        misfire_grace_time=30,  # Skip if >30s late
    )

    logger.info(f"Scheduler started. Next run in {config.POLL_INTERVAL_MINUTES} minute(s). Press Ctrl+C to stop.\n")

    try:
        scheduler.start()
    except (KeyboardInterrupt, SystemExit):
        logger.info("Scraper stopped by user.")
