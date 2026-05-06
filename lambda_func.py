import json
import os
import time
from datetime import datetime, timezone
import urllib.request
import urllib.error
import boto3

dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(os.environ['TABLE_NAME'])

STEAM_URL = "https://api.steampowered.com/ISteamUserStats/GetNumberOfCurrentPlayers/v1/?appid=730"
APP_ID = "730"

def lambda_handler(event, context):
    try:
        with urllib.request.urlopen(STEAM_URL, timeout=10) as resp:
            data = json.loads(resp.read())
        
        # Steam returns result=1 on success
        if data.get("response", {}).get("result") != 1:
            print(f"Steam returned non-success result: {data}")
            return {"statusCode": 200, "body": "skipped: bad upstream result"}
        
        player_count = data["response"]["player_count"]
        now = int(time.time())
        iso = datetime.now(timezone.utc).isoformat()
        
        table.put_item(Item={
            "app_id": APP_ID,
            "timestamp": now,
            "player_count": player_count,
            "iso_time": iso,
        })
        
        print(f"Wrote {player_count} players at {iso}")
        return {"statusCode": 200, "body": f"ok: {player_count}"}
    
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError) as e:
        # Upstream is flaky — log and exit cleanly so the next run still fires
        print(f"Fetch failed: {e}")
        return {"statusCode": 200, "body": "skipped: fetch failed"}
    except Exception as e:
        print(f"Unexpected error: {e}")
        return {"statusCode": 200, "body": "skipped: error"}