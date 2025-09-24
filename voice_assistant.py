import os
import re
from dotenv import load_dotenv
from datetime import datetime, timedelta
import pytz
import dateparser
from rapidfuzz import fuzz, process

from elevenlabs.client import ElevenLabs
from elevenlabs.conversational_ai.conversation import Conversation
from elevenlabs.conversational_ai.default_audio_interface import DefaultAudioInterface
from elevenlabs.types import ConversationConfig

from google_calendar_service import (
    get_calendar_service,
    get_todays_events,
    add_event,
    move_event,
    delete_event,
)

load_dotenv()

AGENT_ID = os.getenv("AGENT_ID")
API_KEY = os.getenv("API_KEY")

user_name = "KJ"
timezone = pytz.timezone("America/New_York")  # Change to your timezone

# Initialize calendar service
service = get_calendar_service()
events = get_todays_events(service)

if not events:
    schedule = "You have no events scheduled today."
else:
    schedule = "; ".join(
        f"{event['summary']} at {event['start'].get('dateTime', event['start'].get('date'))}"
        for event in events
    )

prompt = f"You are a helpful assistant. Your interlocutor has the following schedule: {schedule}."
first_message = f"Hello {user_name}, how can I help you today?"

conversation_override = {
    "agent": {
        "prompt": {"prompt": prompt},
        "first_message": first_message,
    }
}

config = ConversationConfig(
    user_id=user_name,
    conversation_config_override=conversation_override,
    extra_body={},
    dynamic_variables={},
)

client = ElevenLabs(api_key=API_KEY)


# ---------------------------
# Conversation Callbacks
# ---------------------------
def print_agent_response(response):
    print(f"Agent: {response}")


def print_interrupted_response(original, corrected):
    print(f"Agent interrupted, truncated response: {corrected}")


def print_user_transcript(transcript):
    print(f"User: {transcript}")
    transcript_lower = transcript.lower()

    if "add event" in transcript_lower or "schedule" in transcript_lower:
        handle_event_creation(transcript)
    elif "move event" in transcript_lower or "reschedule" in transcript_lower:
        handle_event_move(transcript)
    elif "delete event" in transcript_lower or "remove event" in transcript_lower:
        handle_event_delete(transcript)


# ---------------------------
# Event Handlers
# ---------------------------
def handle_event_creation(transcript):
    """Create an event using natural language parsing."""
    summary_match = re.search(r"(?:add event|schedule)\s+(.*)", transcript, re.IGNORECASE)
    summary_text = summary_match.group(1).strip() if summary_match else "New Event"

    parsed_time = dateparser.parse(transcript, settings={"RETURN_AS_TIMEZONE_AWARE": True})

    if parsed_time:
        start = parsed_time.astimezone(timezone)
    else:
        start = datetime.now(timezone) + timedelta(hours=1)

    end = start + timedelta(hours=1)

    created = add_event(service, summary_text, start, end, str(timezone))
    if created:
        print(f"✅ Event created: {created['summary']} at {created['start']['dateTime']}")


def handle_event_move(transcript):
    """Move an existing event to a new time."""
    name_match = re.search(r"move event (.*?) to (.*)", transcript, re.IGNORECASE)
    if not name_match:
        print("❌ Could not parse move request. Try: 'Move event Meeting to tomorrow at 3pm'")
        return

    event_name, time_str = name_match.groups()
    events = get_todays_events(service)
    event_to_move = find_best_event_match(events, event_name)

    if not event_to_move:
        print(f"❌ No event found matching '{event_name}'")
        return

    parsed = dateparser.parse(time_str, settings={"RETURN_AS_TIMEZONE_AWARE": True})
    if not parsed:
        print(f"❌ Could not understand time: '{time_str}'")
        return

    new_start = parsed.astimezone(timezone)
    new_end = new_start + timedelta(hours=1)

    updated = move_event(service, event_to_move['id'], new_start, new_end, str(timezone))
    if updated:
        print(f"✅ Event '{updated['summary']}' moved to {updated['start']['dateTime']}")


def handle_event_delete(transcript):
    """Delete an event by name."""
    name_match = re.search(r"(?:delete|remove) event (.*)", transcript, re.IGNORECASE)
    if not name_match:
        print("❌ Could not parse delete request. Try: 'Delete event Meeting'")
        return

    event_name = name_match.group(1).strip()
    events = get_todays_events(service)
    event_to_delete = find_best_event_match(events, event_name)

    if not event_to_delete:
        print(f"❌ No event found matching '{event_name}'")
        return

    if delete_event(service, event_to_delete['id']):
        print(f"🗑️ Event '{event_to_delete['summary']}' deleted.")


# ---------------------------
# Helper
# ---------------------------
def find_best_event_match(events, query):
    """Return the best matching event by summary using fuzzy matching."""
    if not events:
        return None
    summaries = [e['summary'] for e in events]
    match, score, idx = process.extractOne(query, summaries, scorer=fuzz.partial_ratio)
    if score > 70:
        return events[idx]
    return None


# ---------------------------
# Start Conversation
# ---------------------------
conversation = Conversation(
    client,
    AGENT_ID,
    config=config,
    requires_auth=True,
    audio_interface=DefaultAudioInterface(),
    callback_agent_response=print_agent_response,
    callback_agent_response_correction=print_interrupted_response,
    callback_user_transcript=print_user_transcript,
)

conversation.start_session()
