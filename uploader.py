import os
import time
import logging
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload
from googleapiclient.errors import HttpError
from google.oauth2.credentials import Credentials

logger = logging.getLogger(__name__)

class UploadError(Exception):
    pass

def get_authenticated_service():
    """Builds the YouTube API service using the stored refresh token."""
    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN")

    if not all([client_id, client_secret, refresh_token]):
        raise UploadError("Missing YouTube OAuth credentials in environment variables.")

    try:
        creds = Credentials(
            token=None,  # Google lib will use refresh token to get a new token
            refresh_token=refresh_token,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
        )

        return build("youtube", "v3", credentials=creds, cache_discovery=False)
    except Exception as e:
         raise UploadError(f"Authentication failed: {str(e)}")

def run(video_path: str, title: str, description: str, tags: list[str]) -> str:
    """
    Uploads a processed video to YouTube as a Short.
    
    Args:
        video_path: Path to the finalized video
        title: YouTube title
        description: YouTube description
        tags: List of tags
        
    Returns:
        str: The YouTube URL of the uploaded video
        
    Raises:
        UploadError: If the upload completely fails after retries or quota exceeded
    """
    logger.info("Upload started")
    
    if not os.path.exists(video_path):
        raise UploadError(f"Video file not found for upload: {video_path}")

    youtube = get_authenticated_service()

    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "22"  # People & Blogs
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False
        }
    }

    try:
        media = MediaFileUpload(
            video_path,
            chunksize=-1,
            resumable=True,
            mimetype="video/mp4"
        )

        request = youtube.videos().insert(
            part=",".join(body.keys()),
            body=body,
            media_body=media
        )

        response = None
        retries = 0
        max_retries = 3

        while response is None:
            try:
                status, response = request.next_chunk()
                if status:
                    progress = int(status.progress() * 100)
                    if progress % 25 == 0:
                        logger.info(f"Upload progress: {progress}%")
            
            except HttpError as e:
                if e.resp.status in [403]:
                    logger.error(f"Quota exceeded or permission denied: {e.content}")
                    raise UploadError("quota_exceeded")
                elif e.resp.status in [400]:
                    logger.error(f"Bad request: {e.content}")
                    raise UploadError(f"Bad request: {str(e)}")
                elif e.resp.status in [500, 502, 503, 504]:
                    if retries < max_retries:
                        retries += 1
                        sleep_time = 30 * retries
                        logger.warning(f"Server error {e.resp.status}, retrying in {sleep_time}s (attempt {retries}/{max_retries})")
                        time.sleep(sleep_time)
                    else:
                        raise UploadError(f"Max retries reached. Upload failed: {str(e)}")
                else:
                    raise UploadError(f"Unexpected HTTP error {e.resp.status}: {str(e)}")

        video_id = response.get('id')
        if not video_id:
            raise UploadError("Upload seeming completed but no video ID was returned.")
            
        youtube_url = f"https://youtu.be/{video_id}"
        logger.info(f"Upload complete with URL: {youtube_url}")
        
        return youtube_url

    except UploadError:
        raise
    except Exception as e:
        logger.error(f"Unexpected upload error: {str(e)}")
        raise UploadError(f"Upload failed: {str(e)}")
