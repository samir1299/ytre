import os
import subprocess
import logging
import time

logger = logging.getLogger(__name__)

class ProcessingError(Exception):
    pass

def run(input_path: str) -> str:
    """
    Transforms the video to alter its fingerprint and prepare it for YouTube Shorts.
    
    Args:
        input_path: Path to the input video file (e.g., 'video.mp4')
        
    Returns:
        str: Path to the processed video ('final.mp4')
        
    Raises:
        ProcessingError: If ffmpeg processing fails.
    """
    output_path = "final.mp4"
    
    logger.info(f"Starting ffmpeg processing for {input_path}")
    start_time = time.time()
    
    # Remove existing output file if it exists
    if os.path.exists(output_path):
        os.remove(output_path)
        
    # Check if the video has an audio stream using ffprobe
    has_audio = False
    try:
        probe_cmd = [
            "ffprobe", 
            "-v", "error", 
            "-select_streams", "a", 
            "-show_entries", "stream=codec_name", 
            "-of", "default=noprint_wrappers=1:nokey=1", 
            input_path
        ]
        probe_result = subprocess.run(probe_cmd, stdout=subprocess.PIPE, text=True, check=True)
        if probe_result.stdout.strip():
            has_audio = True
    except subprocess.CalledProcessError:
        logger.warning("Could not probe video for audio. Assuming no audio.")

    # Base ffmpeg command based on PRD
    cmd = [
        "ffmpeg", 
        "-y",               # Overwrite output
        "-i", input_path,
        "-vf", "scale=1080:1920:force_original_aspect_ratio=decrease,pad=1080:1920:(ow-iw)/2:(oh-ih)/2,eq=brightness=0.01:saturation=1.01",
        "-c:v", "libx264",
        "-preset", "fast",
        "-crf", "23"
    ]
    
    if has_audio:
        cmd.extend([
            "-c:a", "aac",
            "-b:a", "128k",
            "-af", "loudnorm"
        ])
    else:
        # If no audio, explicitly strip audio streams if any exist partially
        cmd.extend(["-an"])
        
    cmd.extend([
        "-movflags", "+faststart",
        output_path
    ])
    
    try:
        # Maximum processing time: 5 minutes (300 seconds)
        process = subprocess.run(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=300,
            shell=os.name == 'nt'
        )
        
        if process.returncode != 0:
             logger.error(f"ffmpeg failed: {process.stderr}")
             raise ProcessingError(f"ffmpeg failed with return code {process.returncode}")
             
        if not os.path.exists(output_path):
             raise ProcessingError("Output file final.mp4 was not created")
             
        duration = time.time() - start_time
        logger.info(f"ffmpeg processing complete in {duration:.2f} seconds")
        
        return output_path
        
    except subprocess.TimeoutExpired:
        logger.error("Processing timed out after 5 minutes")
        raise ProcessingError("ffmpeg processing timed out")
    except Exception as e:
        logger.error(f"Processing error: {str(e)}")
        raise ProcessingError(f"Processing failed: {str(e)}")
