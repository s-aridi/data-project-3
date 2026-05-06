import logging
import time
from datetime import datetime, timezone
from decimal import Decimal

import boto3
from boto3.dynamodb.conditions import Key
from chalice import Chalice

app = Chalice(app_name='cs2-api')
app.log.setLevel(logging.INFO)

TABLE_NAME = "cs2_players"
APP_ID = "730"  # CS2's Steam app ID

# Initialize DynamoDB once (reused across warm invocations)
dynamodb = boto3.resource('dynamodb')
table = dynamodb.Table(TABLE_NAME)


def _format_count(n):
    """Format a number with commas: 608375 -> '608,375'."""
    return f"{int(n):,}"


def _human_time_ago(unix_ts):
    """Convert a unix timestamp into a human-readable 'X minutes ago' string."""
    delta = int(time.time()) - int(unix_ts)
    if delta < 60:
        return f"{delta} seconds ago"
    if delta < 3600:
        return f"{delta // 60} minutes ago"
    if delta < 86400:
        return f"{delta // 3600} hours ago"
    return f"{delta // 86400} days ago"


@app.route('/')
def index():
    app.log.info("Zone apex called")
    return {
        "about": "Tracks Counter-Strike 2 concurrent player count on Steam, sampled every 5 minutes.",
        "resources": ["current", "trend", "plot"],
    }


@app.route('/current')
def current():
    app.log.info("Current resource called")
    try:
        # Query the most recent record by sorting descending and limiting to 1
        result = table.query(
            KeyConditionExpression=Key('app_id').eq(APP_ID),
            ScanIndexForward=False,  # descending = newest first
            Limit=1,
        )
        items = result.get('Items', [])
        if not items:
            app.log.warning("No items found in cs2_players table")
            return {"response": "No data available yet — ingestion may not have run."}

        item = items[0]
        count = _format_count(item['player_count'])
        ago = _human_time_ago(item['timestamp'])
        msg = f"{count} players currently in CS2 (as of {ago})."
        app.log.info(f"Current returned: {msg}")
        return {"response": msg}

    except Exception as e:
        app.log.error(f"Error in /current: {e}", exc_info=True)
        return {"response": f"Error retrieving current player count: {e}"}


@app.route('/trend')
def trend():
    app.log.info("Trend resource called")
    try:
        now = int(time.time())
        day_ago = now - 86400  # 24 hours in seconds

        result = table.query(
            KeyConditionExpression=Key('app_id').eq(APP_ID) & Key('timestamp').between(day_ago, now),
        )
        items = result.get('Items', [])

        if not items:
            app.log.warning("No items found in last 24h")
            return {"response": "No data available for the last 24 hours."}

        counts = [int(item['player_count']) for item in items]
        peak = max(counts)
        low = min(counts)
        avg = sum(counts) // len(counts)
        latest = counts[-1]  # items come back sorted ascending by timestamp

        msg = (
            f"Last 24h CS2 stats: latest {_format_count(latest)}, "
            f"peak {_format_count(peak)}, low {_format_count(low)}, "
            f"average {_format_count(avg)} ({len(items)} samples)."
        )
        app.log.info(f"Trend returned: {msg}")
        return {"response": msg}

    except Exception as e:
        app.log.error(f"Error in /trend: {e}", exc_info=True)
        return {"response": f"Error computing trend: {e}"}


@app.route('/plot')
def plot():
    app.log.info("Plot resource called")
    return {"response": "https://cs2-plots-saridi.s3.us-east-1.amazonaws.com/cs2/latest.svg"}