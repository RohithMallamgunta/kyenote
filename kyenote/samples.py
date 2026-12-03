"""Sample sentences for the prefilled practice boxes ("Try different text" cycles them).

The first item of each list is the original sample, so a fresh box looks exactly as before.
"""

EDIT_SAMPLES = (
    "hey can u send me the report by tmrw, its kinda urgent. thanks",
    "pls let the team know the meeting is moved to 4pm, sorry for the late notice",
    "i think we should go ahead with the second option, its cheaper and faster",
    "thx for ur help today, really appreciate it. lets catch up next week",
    "the invoice is attached. can u confirm u got it and let me know if anything is missing",
)

READ_SAMPLES = (
    "Your voice turns into clean text in any app, and any text can be read back to you.",
    "Your meeting with the design team has moved to Thursday at four in the afternoon.",
    "Select any paragraph on screen to hear it read aloud, or summarized first.",
    "Good morning. Today looks clear until lunch, with two calls in the afternoon.",
)

SETUP_READ_SAMPLES = (
    "This sentence can be read aloud.",
    "Hello! This is how your reading voice sounds.",
    "Namaste. Read Aloud speaks English and Indian languages.",
    "Thanks for trying Read Aloud.",
)

# Setup's Read Aloud practice: long enough (4-5 lines) that "Summarize and read" gives a
# clearly shorter summary. Never uses the app's own name (Read Aloud would say it oddly).
PRACTICE_READ_SAMPLES = (
    "Our weekly team meeting has moved from Tuesday to Thursday at four in the afternoon, because two of "
    "the speakers are travelling this week. Please bring the latest sales numbers and one idea for improving "
    "customer support. The meeting will run for about an hour, and snacks will be served in the second-floor "
    "lounge. If you cannot attend, send your update to Priya by Wednesday evening so she can share it with everyone.",
    "The city library is extending its opening hours from next Monday. It will now open at eight in the morning "
    "and close at nine at night on weekdays, and stay open until six on Saturdays. A new quiet study room with "
    "forty desks is also opening on the third floor. Library cards can now be renewed online, and late fees for "
    "children's books have been removed completely.",
    "Monsoon rains are expected to reach the southern coast by the end of this week, about five days earlier than "
    "usual. Farmers have been advised to finish sowing rice and pulses before the heavy showers begin. The weather "
    "office says rainfall this season should be close to normal, which is good news after two dry years. Coastal "
    "towns have been asked to clear drains and keep emergency teams ready.",
)
