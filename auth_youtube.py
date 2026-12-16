"""Run once on your laptop to let the agent upload to your channel.

    python auth_youtube.py

It opens a Google sign-in page, then prints a token. Save that token as the
GitHub secret YT_TOKEN_JSON. Needs client_secret.json from Google Cloud (see README).
"""
from google_auth_oauthlib.flow import InstalledAppFlow

from agent.uploader import SCOPES

flow = InstalledAppFlow.from_client_secrets_file("client_secret.json", SCOPES)
creds = flow.run_local_server(port=0)
token = creds.to_json()
with open("token.json", "w") as f:
    f.write(token)
print("\nCopy everything below into the GitHub secret YT_TOKEN_JSON:\n")
print(token)
