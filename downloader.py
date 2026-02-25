import os
import json
import logging
import subprocess

logger = logging.getLogger(__name__)

class DownloadError(Exception):
    pass

def run(reel_id: str) -> dict:
    """
    Downloads a reel video and its metadata from Instagram.
    
    Args:
        reel_id: The Instagram shortcode for the reel.
        
    Returns:
        dict: Paths to the downloaded video and metadata files.
        
    Raises:
        DownloadError: If the yt-dlp process fails.
    """
    video_path = "video.mp4"
    metadata_path = "metadata.json"
    url = f"https://www.instagram.com/reel/{reel_id}/"

    logger.info(f"Starting download for reel: {reel_id}")
    
    # Remove existing files if they exist
    if os.path.exists(video_path):
        os.remove(video_path)
    if os.path.exists("video.info.json"):
        os.remove("video.info.json")

    import instaloader
    import re
    import shutil
    import requests

    L = instaloader.Instaloader(
        download_pictures=False,
        download_video_thumbnails=False,
        download_geotags=False,
        download_comments=False,
        save_metadata=False,
        compress_json=False
    )
    ig_user = os.environ.get("INSTAGRAM_USERNAME")
    ig_pass = os.environ.get("INSTAGRAM_PASSWORD")
    if ig_user and ig_pass:
        try:
            logger.info("Logging into Instagram account using Instaloader...")
            L.login(ig_user, ig_pass)
        except Exception as e:
            logger.warning(f"Instagram login failed: {str(e)} - Continuing anonymously...")

    try:
        logger.info(f"Fetching post metadata for reel ID: {reel_id}")
        post = instaloader.Post.from_shortcode(L.context, reel_id)

        if not post.is_video:
            raise DownloadError(f"Post {reel_id} is not a video")

        # Download video manually to ensure it's named video.mp4 directly
        video_url = post.video_url
        logger.info("Downloading video file...")
        response = requests.get(video_url, stream=True)
        response.raise_for_status()
        
        with open(video_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)

        original_caption = post.caption if post.caption else ""
        hashtags = post.caption_hashtags if post.caption_hashtags else []
            
        duration = post.video_duration if post.video_duration else 0.0

        clean_metadata = {
            "reel_id": reel_id,
            "original_caption": original_caption,
            "hashtags": hashtags,
            "duration_seconds": duration,
            "source_url": url
        }

        with open(metadata_path, 'w', encoding='utf-8') as f:
            json.dump(clean_metadata, f, indent=2, ensure_ascii=False)

        file_size = os.path.getsize(video_path) / (1024 * 1024)
        logger.info(f"Download complete. Size: {file_size:.2f} MB")

        return {
            "video_path": video_path,
            "metadata_path": metadata_path
        }

    except Exception as e:
        logger.error(f"Download error: {str(e)}")
        raise DownloadError(f"Download failed: {str(e)}")
