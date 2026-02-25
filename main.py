import os
import sys
import logging
import traceback

import downloader
import processor
import ai_writer
import uploader

# Configure logging for main orchestrator
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [%(name)s] [%(levelname)s] %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger('main')

QUEUE_FILE = "queue.txt"
SEEN_FILE = "seen.txt"

def load_queue() -> list:
    """Loads all IDs from the queue file, ordered."""
    if not os.path.exists(QUEUE_FILE):
        return []
    with open(QUEUE_FILE, 'r', encoding='utf-8') as f:
        return [line.strip() for line in f if line.strip()]

def save_queue(ids: list):
    """Overwrites the queue file with the remaining IDs."""
    with open(QUEUE_FILE, 'w', encoding='utf-8') as f:
        for rid in ids:
            f.write(f"{rid}\n")

def mark_as_seen(reel_id: str):
    """Appends an ID to the seen file."""
    with open(SEEN_FILE, 'a', encoding='utf-8') as f:
        f.write(f"{reel_id}\n")

def cleanup_files(*files):
    """Deletes temporary files."""
    cleaned = 0
    for f in files:
        if f and os.path.exists(f):
            try:
                os.remove(f)
                cleaned += 1
            except Exception as e:
                logger.warning(f"Failed to delete {f}: {str(e)}")
    if cleaned > 0:
        logger.info("Files cleaned up")

def run_pipeline():
    """
    Executes the full upload pipeline for one reel.
    """
    queue = load_queue()
    
    if not queue:
        logger.info("Queue empty, exiting")
        sys.exit(0)
        
    reel_id = queue[0]
    logger.info(f"Pipeline start with reel ID: {reel_id}")
    
    video_path = None
    metadata_path = None
    final_path = None
    
    try:
        # Step 4: Download
        dl_res = downloader.run(reel_id)
        video_path = dl_res['video_path']
        metadata_path = dl_res['metadata_path']
        
        # Step 5: Process (ffmpeg)
        final_path = processor.run(video_path)
        
        # Step 6: AI Rewrite
        ai_res = ai_writer.run(metadata_path)
        title = ai_res['title']
        description = ai_res['description'] + " #shorts"
        tags = ai_res['tags']
        
        # Step 7: Upload
        dry_run = os.environ.get("DRY_RUN", "false").lower() == "true"
        if dry_run:
            logger.info(f"[DRY RUN] Skipping upload for: {title}")
            youtube_url = "https://youtu.be/dry_run_placeholder"
        else:
            youtube_url = uploader.run(final_path, title, description, tags)
        
        # Step 8: Append to seen.txt
        if not dry_run:
            mark_as_seen(reel_id)
        
        # Step 9: Remove from queue.txt
        if not dry_run:
            queue.pop(0)
            save_queue(queue)
        
        # Step 10: Cleanup
        cleanup_files(video_path, metadata_path, final_path)
        
        # Step 11: Log Success
        if dry_run:
            logger.info(f"[DRY RUN] Pipeline completed successfully. Link would be: {youtube_url}")
        else:
            logger.info(f"Upload complete and verified. URL: {youtube_url}")
        
    except uploader.UploadError as e:
        if str(e) == "quota_exceeded":
            # Quota exceeded. Leave in queue, do not mark as seen.
            logger.error(f"YouTube Quota Exceeded. Leaving {reel_id} in queue.")
            sys.exit(1)
        else:
            # Other upload errors (400, or 3x retries failed). Leave in queue.
            logger.error(f"Upload failed for {reel_id}: {str(e)}")
            logger.error(traceback.format_exc())
            sys.exit(1)
            
    except Exception as e:
        # Pipeline exception (download, process, ai_writer, unseen). Leave in queue.
        logger.error(f"Pipeline failed for {reel_id}: {str(e)}")
        logger.error(traceback.format_exc())
        sys.exit(1)

if __name__ == "__main__":
    import time
    from datetime import datetime, timedelta
    import random

    while True:
        now = datetime.now()
        
        # Calculate next 2:00 AM
        next_run_base = now.replace(hour=2, minute=0, second=0, microsecond=0)
        
        # If it's already past 3:00 AM, schedule for tomorrow
        if now.hour >= 3:
            next_run_base += timedelta(days=1)
            
        # Add a random number of minutes between 0 and 60 to pick a time between 2 AM and 3 AM
        random_minutes = random.randint(0, 59)
        next_run = next_run_base + timedelta(minutes=random_minutes)
        
        # If the generated random time is in the past (e.g. it's 2:15 AM and random was 2:05 AM), 
        # schedule for tomorrow's 2 AM window instead.
        if next_run <= now:
            next_run = next_run_base + timedelta(days=1, minutes=random_minutes)

        sleep_seconds = (next_run - now).total_seconds()
        hours, remainder = divmod(sleep_seconds, 3600)
        minutes, seconds = divmod(remainder, 60)
        
        logger.info(f"Sleeping for {int(hours)}h {int(minutes)}m until next upload window at {next_run.strftime('%Y-%m-%d %H:%M:%S')} (Local Container Time).")
        time.sleep(sleep_seconds)

        try:
            logger.info("Awake! Running collector to look for new reels...")
            import collector
            collector.run()
        except Exception as e:
            logger.error(f"Collector failed: {str(e)}")
            # Continue anyway, queue might still have items

        run_pipeline()
