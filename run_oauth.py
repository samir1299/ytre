import os
import sys

try:
    from google_auth_oauthlib.flow import InstalledAppFlow
except ImportError:
    print("Please install google-auth-oauthlib first: pip install google-auth-oauthlib")
    sys.exit(1)

# The single scope needed to upload YouTube videos
SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]

def main():
    """
    Runs the one-time Google OAuth 2.0 flow to obtain a long-lived refresh token.
    This token is then printed to the console so the user can save it as an 
    environment variable (YOUTUBE_REFRESH_TOKEN) in Railway.
    """
    client_secrets_file = "client_secrets.json"
    
    if not os.path.exists(client_secrets_file):
        print(f"Error: {client_secrets_file} not found.")
        print("Please download your OAuth 2.0 Client credentials JSON from Google Cloud Console")
        print("and save it in this directory as 'client_secrets.json'.")
        sys.exit(1)
        
    print("Starting OAuth flow. Your browser should open automatically.")
    print("If it does not, click the link provided below.")
    print("-" * 50)
    
    try:
        flow = InstalledAppFlow.from_client_secrets_file(client_secrets_file, SCOPES)
        
        # This opens a local web server (port 8080) to receive the callback from Google
        creds = flow.run_local_server(port=8080)
        
        print("\n" + "=" * 50)
        print("SUCCESS! AUTHENTICATION COMPLETE.")
        print("=" * 50)
        print("\nYour long-lived REFRESH TOKEN is:\n")
        print(creds.refresh_token)
        print("\n" + "-" * 50)
        print("IMPORTANT NEXT STEPS:")
        print("1. Copy the REFRESH TOKEN above.")
        print("2. Go to your Railway project dashboard.")
        print("3. Add a new variable: YOUTUBE_REFRESH_TOKEN")
        print("4. Paste the token as the value.")
        print("5. Delete your local 'client_secrets.json' file (do NOT commit it!)")
        
    except Exception as e:
        print(f"\nError during authentication: {str(e)}")
        sys.exit(1)

if __name__ == "__main__":
    main()
