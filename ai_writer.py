import os
import json
import logging
from groq import Groq

logger = logging.getLogger(__name__)

class AIWriterError(Exception):
    pass

def run(metadata_path: str) -> dict:
    """
    Rewrites the original Instagram caption into a YouTube Shorts optimized
    title, description, and tags array using Groq API.
    
    Args:
        metadata_path: Path to the metadata.json file from the downloader.
        
    Returns:
        dict: {
            "title": str,
            "description": str,
            "tags": list[str]
        }
    """
    api_key = os.getenv("GROQ_API_KEY")
    client = Groq(api_key=api_key) if api_key else None
    
    try:
        with open(metadata_path, 'r', encoding='utf-8') as f:
            metadata = json.load(f)
            
        original_caption = metadata.get("original_caption", "")
        hashtags = metadata.get("hashtags", [])
    except Exception as e:
        logger.warning(f"Failed to read metadata file: {str(e)}")
        original_caption = ""
        hashtags = []

    # Fallback function
    def use_fallback():
        logger.warning("AI fallback triggered. Using original metadata.")
        
        # Max 100 chars, try to cut at word boundary
        title = original_caption[:100]
        if len(original_caption) > 100:
            last_space = title.rfind(" ")
            if last_space > 0:
                title = title[:last_space]
            title = title.strip() + "..."
            
        if not title:
            title = "YouTube Short"
            
        return {
            "title": title,
            "description": original_caption[:5000],  # YT limit
            "tags": [tag.strip("#") for tag in hashtags][:15]
        }

    if not client:
        logger.warning("GROQ_API_KEY not found. Triggering fallback.")
        return use_fallback()

    prompt = f"""You are a YouTube Shorts content writer. Given the following Instagram reel caption and hashtags, 
rewrite them for YouTube. Make the title a compelling hook (under 100 characters). 
Write a natural description (200-500 characters). Generate 5-15 relevant tags without # symbols.

Original caption:
{original_caption}

Original hashtags:
{', '.join(hashtags)}

Respond ONLY in this JSON format:
{{
  "title": "...",
  "description": "...",
  "tags": ["tag1", "tag2"]
}}"""

    model = "llama-3.3-70b-versatile"
    
    # Try up to 2 times
    for attempt in range(2):
        try:
            logger.info(f"Groq API request sent (attempt {attempt + 1})")
            completion = client.chat.completions.create(
                model=model,
                messages=[
                    {"role": "user", "content": prompt}
                ],
                temperature=0.8,
                max_tokens=400,
                response_format={"type": "json_object"}
            )
            
            response_content = completion.choices[0].message.content
            result = json.loads(response_content)
            
            # Validate required fields
            if "title" in result and "description" in result and "tags" in result:
                 logger.info(f"Groq response received, title preview: {result['title'][:30]}...")
                 
                 # Enforce title limit just in case the AI failed to listen
                 if len(result['title']) > 100:
                     result['title'] = result['title'][:97] + "..."
                     
                 # Ensure tags are a list
                 if not isinstance(result['tags'], list):
                     result['tags'] = [str(result['tags'])]
                     
                 return result
                 
            logger.warning(f"Groq response missing required fields: {response_content}")
            
        except json.JSONDecodeError as e:
            logger.warning(f"Groq returned invalid JSON: {str(e)}")
        except Exception as e:
            logger.warning(f"Groq API error on attempt {attempt + 1}: {str(e)}")
            
    # If we get here, both attempts failed
    return use_fallback()
