import os
import subprocess
import logging
import sys

# Configure logging for collector
logging.basicConfig(
    level=logging.INFO,
    format='[%(asctime)s] [collector] [%(levelname)s] %(message)s',
    handlers=[logging.StreamHandler(sys.stdout)]
)
logger = logging.getLogger(__name__)

QUEUE_FILE = "queue.txt"
SEEN_FILE = "seen.txt"

def load_ids(filepath: str) -> set:
    """Loads reel IDs from a file into a set."""
    if not os.path.exists(filepath):
        return set()
    with open(filepath, 'r', encoding='utf-8') as f:
        return {line.strip() for line in f if line.strip()}

def append_ids(filepath: str, new_ids: list):
    """Appends multiple IDs to a file."""
    if not new_ids:
        return
    with open(filepath, 'a', encoding='utf-8') as f:
        for rid in new_ids:
            f.write(f"{rid}\n")

def run():
    """
    Scans the target Instagram account, extracts all reel IDs, 
    and populates queue.txt without adding duplicates already in seen.txt.
    """
    import re
    from instagrapi import Client
    from instagrapi.exceptions import ClientError

    target_url = os.environ.get("INSTAGRAM_TARGET_URL")
    if not target_url:
        logger.error("INSTAGRAM_TARGET_URL environment variable is not set")
        sys.exit(1)

    logger.info(f"Starting collector for URL: {target_url}")

    # Extract username from URL
    match = re.search(r'instagram\.com/([^/?#]+)', target_url)
    if not match:
        logger.error(f"Could not extract username from URL: {target_url}")
        sys.exit(1)
    username = match.group(1).rstrip('/')

    seen_ids = load_ids(SEEN_FILE)
    queued_ids = load_ids(QUEUE_FILE)

    import instaloader

    L = instaloader.Instaloader()
    # No login needed to fetch the latest 10 public posts usually, but we keep option
    ig_user = os.environ.get("INSTAGRAM_USERNAME")
    ig_pass = os.environ.get("INSTAGRAM_PASSWORD")
    if ig_user and ig_pass:
        try:
            logger.info("Logging into Instagram account using Instaloader...")
            L.login(ig_user, ig_pass)
        except Exception as e:
            logger.warning(f"Instagram login failed: {str(e)} - Continuing anonymously...")

    try:
        logger.info(f"Fetching posts for profile: {username}")
        profile = instaloader.Profile.from_username(L.context, username)
        
        recent_videos = []
        for i, post in enumerate(profile.get_posts()):
            if i >= 10:
                break
                
            if post.is_video:
                # Add a tuple of (views, shortcode)
                views = post.video_view_count if post.video_view_count else 0
                recent_videos.append((views, post.shortcode))

        logger.info(f"Found {len(recent_videos)} reels in the last 10 posts.")

        # Sort videos by views descending
        recent_videos.sort(key=lambda x: x[0], reverse=True)

        new_ids_list = []
        for views, rid in recent_videos:
            if rid not in seen_ids and rid not in queued_ids:
                logger.info(f"Selected unseen reel: {rid} with {views} views.")
                new_ids_list.append(rid)
                break # Only queue ONE reel

        if not new_ids_list:
            logger.info("No new unseen reels found in the latest 10 posts. Exiting.")
            return

        append_ids(QUEUE_FILE, new_ids_list)
        logger.info(f"Collector: {len(new_ids_list)} new reel queued. Queue depth: {len(queued_ids) + len(new_ids_list)}")

    except Exception as e:
        logger.error(f"Collector error: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    run()
