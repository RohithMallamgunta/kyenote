"""Language codes, scripts and Bulbul voices.

Dictate takes 22 Indian languages plus English (or `auto`). Bulbul speaks 11.
The voice list is the bulbul:v4-flash persona catalog from
https://docs.sarvam.ai/api/api-guides-tutorials/text-to-speech/voices (Nov 2026).
"""

from __future__ import annotations

import unicodedata

DICTATE_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "Auto-detect"),
    ("en-IN", "English"),
    ("hi-IN", "Hindi"),
    ("ta-IN", "Tamil"),
    ("te-IN", "Telugu"),
    ("kn-IN", "Kannada"),
    ("ml-IN", "Malayalam"),
    ("mr-IN", "Marathi"),
    ("bn-IN", "Bengali"),
    ("gu-IN", "Gujarati"),
    ("pa-IN", "Punjabi"),
    ("or-IN", "Odia"),
    ("as-IN", "Assamese"),
    ("ur-IN", "Urdu"),
    ("ne-IN", "Nepali"),
    ("kok-IN", "Konkani"),
    ("ks-IN", "Kashmiri"),
    ("sd-IN", "Sindhi"),
    ("sa-IN", "Sanskrit"),
    ("sat-IN", "Santali"),
    ("mni-IN", "Manipuri"),
    ("brx-IN", "Bodo"),
    ("mai-IN", "Maithili"),
    ("doi-IN", "Dogri"),
]
DICTATE_CODES = {code for code, _ in DICTATE_LANGUAGES}

SCRIPT_MODES: list[tuple[str, str, str]] = [
    ("translit", "English letters", "naalaikku meeting irukku, call pannunga  ·  kal milte hain"),
    ("codemix", "Mixed", "Tamil or Hindi words in native script, English words in Latin letters"),
    ("transcribe", "Native script", "Everything in one script"),
]
SCRIPT_CODES = {code for code, _, _ in SCRIPT_MODES}

STYLE_PRESETS = ("clean", "light")  # v4: "As heard" removed

# Bulbul language codes (note: Bulbul uses od-IN for Odia; Dictate uses or-IN).
TTS_LANGUAGES: list[tuple[str, str]] = [
    ("auto", "Auto-detect"),
    ("en-IN", "English"),
    ("hi-IN", "Hindi"),
    ("ta-IN", "Tamil"),
    ("te-IN", "Telugu"),
    ("kn-IN", "Kannada"),
    ("ml-IN", "Malayalam"),
    ("mr-IN", "Marathi"),
    ("bn-IN", "Bengali"),
    ("gu-IN", "Gujarati"),
    ("pa-IN", "Punjabi"),
    ("od-IN", "Odia"),
]
TTS_CODES = {code for code, _ in TTS_LANGUAGES if code != "auto"}
TRANSLIT_CODES = TTS_CODES  # /transliterate supports the same 11

LANGUAGE_NAMES = {code: name for code, name in DICTATE_LANGUAGES + TTS_LANGUAGES}

V4_VOICES = """aarti_hi_customer aayan_hi_conversational aditi_en_stories aditya_hi_conversational aditya_hi_sales
advait_hi_character amelia_en_conversational amit_hi_conversational anand_hi_documentary anand_hi_news
anand_pa_conversation anand_pa_customer aparna_en_companion aparna_en_edtech aparna_hi_customer aparna_hi_kyc
aravind_ta_ads aravind_ta_suspense arnab_bn_conversation aryaman_hi_ads ashok_hi_character ashok_hi_news
ashutosh_hi_conversational ashwin_en_sports_energetic ashwin_en_sports bhavik_gu_conversation bimal_bn_suspense
chaitra_hi_customer chaitra_kn_conversation chaitra_kn_narration chandrika_en_stories chetan_kn_conversation
chhavi_hi_kids chirag_hi_social dev_en_conversational dev_en_recovery deven_en_conversation girish_en_devotional
girish_en_documentary girish_hi_devotional gokul_ta_narration harpreet_pa_narration ishita_en_customer
ishita_en_medical ishita_en_numbers ishita_en_social ishita_en_stories ishita_enhi_companion
ishita_enhi_customer_expressive ishita_enhi_customer ishita_hi_ads_informal ishita_hi_ads ishita_hi_banking
ishita_hi_devotional ishita_hi_edtech ishita_hi_numbers ishita_hi_social ishita_mr_conversational jaspal_pa_banking
kabir_hi_conversational kalpit_en_edtech kavitha_te_conversation kavitha_te_narration kavya_hi_conversational
kunal_hi_kids mahesh_hi_documentary manan_hi_conversational mani_hi_conversational mani_hi_devotional
mohit_hi_conversational mrunal_mr_narration mukul_hi_ads mukul_hi_suspense mukul_mr_stories nachiket_en_ads
nachiket_hi_devotional neha_en_customer neha_en_latenight neha_mr_narration nilesh_mr_conversation nupur_en_kids
ojas_en_social payal_en_edtech pooja_gu_conversational pooja_gu_customer pooja_te_conversation priya_hi_recovery
rahul_hi_conversational ratan_hi_customer_expressive ratan_hi_devotional ratan_hi_documentary ratan_hi_latenight_warm
ratan_hi_latenight ratan_hi_recovery ratan_hi_social ratan_hi_sports rehan_hi_social ritu_en_edtech ritu_en_latenight
ritu_en_medical ritu_en_reels ritu_hi_ads_formal ritu_hi_ads_informal ritu_hi_banking ritu_hi_conversation
ritu_hi_customer_utility ritu_hi_customer_warm ritu_hi_customer ritu_hi_edtech_bot ritu_hi_edtech ritu_hi_insurance
ritu_hi_kids ritu_hi_medical ritu_hi_reels ritu_hi_sales ritu_hi_social_lively ritu_hi_social ritu_mr_insurance
ritu_mr_narration rohan_en_recovery roopa_bn_conversational roopa_en_conversational roopa_hi_companion
roopa_hi_conversational roopa_hi_market roopa_hi_narration roopa_hi_recovery rupali_mr_stories rustom_en_suspense
sanchita_en_companion sanchita_en_insurance sanchita_en_market sanchita_en_recovery sanchita_en_social
sanchita_enhi_companion sanchita_hi_ads_formal sanchita_hi_ads_informal sanchita_hi_assistant sanchita_hi_banking
sanchita_hi_edtech sanchita_hi_feedback sanchita_hi_interview sanchita_hi_kyc sanchita_hi_market sanchita_hi_romantic
sanchita_hi_social sarang_en_narration sarika_hi_conversation shabana_en_edtech shalini_en_companion
shalini_en_customer shalini_enhi_companion shalini_enhi_customer shalini_hi_companion shalini_hi_social
shilpa_hi_narration shreya_hi_conversational shreya_hi_news shruti_hi_edtech shubh_en_ads shubh_en_audiobook
shubh_en_narration_gentle shubh_en_narration shubh_en_numbers shubh_en_recovery shubh_en_sports shubh_enhi_ads
shubh_enhi_banking shubh_enhi_companion shubh_hi_ads shubh_hi_customer shubh_hi_devotional shubh_hi_ecomm
shubh_hi_recovery shubh_hi_stories_dramatic shubh_hi_stories_mixed simran_en_ads simran_en_automobile
simran_en_conversation simran_en_customer simran_en_edtech_bot simran_en_edtech simran_en_narration
simran_en_recovery simran_en_sales simran_en_therapist simran_enhi_banking_expressive simran_enhi_companion
simran_enhi_customer simran_hi_assistant simran_hi_automobile simran_hi_conversation simran_hi_latenight
simran_hi_narration simran_hi_news_breaking simran_hi_news simran_hi_recovery simran_hi_sales
simran_hi_social_energetic simran_hi_social_excited soham_mr_narration sophia_en_conversational suchitra_hi_ecomm
suchitra_kn_narration suhani_hi_social suman_hi_companion sumit_hi_conversational sunny_en_social
sunny_enhi_customer sunny_hi_ads sunny_hi_reels tanya_hi_narration tarun_hi_conversational tarun_hi_sales
tarun_te_narration vaibhav_hi_social vandana_hi_ecomm varun_en_ads varun_en_suspense vijay_ta_narration
vipul_hi_social zarina_en_conversation""".split()

V3_VOICES = (
    "shubh aditya ritu priya neha rahul pooja rohan simran kavya amit dev ishita shreya ratan varun manan sumit "
    "roopa kabir aayan ashutosh advait anand tanya tarun sunny mani gokul vijay shruti suhani mohit kavitha rehan "
    "soham rupali"
).split()

DEFAULT_V4_VOICE = {
    "en-IN": "simran_en_conversation",
    "hi-IN": "ritu_hi_conversation",
    "ta-IN": "gokul_ta_narration",
    "te-IN": "kavitha_te_conversation",
    "kn-IN": "chaitra_kn_conversation",
    "ml-IN": "shubh_enhi_ads",
    "mr-IN": "ishita_mr_conversational",
    "bn-IN": "roopa_bn_conversational",
    "gu-IN": "pooja_gu_conversational",
    "pa-IN": "anand_pa_conversation",
    "od-IN": "shubh_enhi_ads",
}
DEFAULT_V3_VOICE = {
    "en-IN": "simran", "hi-IN": "ritu", "ta-IN": "gokul", "te-IN": "kavitha", "kn-IN": "kavya",
    "ml-IN": "shubh", "mr-IN": "ishita", "bn-IN": "roopa", "gu-IN": "pooja", "pa-IN": "anand", "od-IN": "shubh",
}

_TAG = {"en": "en-IN", "hi": "hi-IN", "ta": "ta-IN", "te": "te-IN", "kn": "kn-IN", "ml": "ml-IN", "mr": "mr-IN",
        "bn": "bn-IN", "gu": "gu-IN", "pa": "pa-IN", "od": "od-IN"}


def voice_language_tag(voice: str) -> str:
    parts = voice.split("_")
    return parts[1] if len(parts) > 2 else ""


def voices_for(language: str, model: str = "bulbul:v4-flash") -> list[str]:
    """Voices that actually support `language` for the chosen model.

    v4 personas are filtered by the language tag in the speaker id. English-Hindi
    mixed voices are only offered for en-IN and hi-IN. v3 speakers all cover the
    11-language set, so the full v3 list is returned for that model.
    """
    if model == "bulbul:v3":
        return list(V3_VOICES)
    tag = next((t for t, code in _TAG.items() if code == language), "")
    own = [v for v in V4_VOICES if voice_language_tag(v) == tag]
    if language in ("en-IN", "hi-IN"):
        mixed = [v for v in V4_VOICES if voice_language_tag(v) == "enhi" and v not in own]
        return own + mixed
    return own or list(own)


def voice_label(voice: str) -> str:
    parts = voice.split("_")
    if len(parts) < 3:
        return voice.title()
    name, tag, style = parts[0], parts[1], " ".join(parts[2:])
    tag_name = {"enhi": "English+Hindi"}.get(tag, LANGUAGE_NAMES.get(_TAG.get(tag, ""), tag))
    return f"{name.title()} · {tag_name} · {style}"


# ---------------------------------------------------------------- scripts

_SCRIPT_RANGES = [
    (0x0900, 0x097F, "Deva"),
    (0x0980, 0x09FF, "Beng"),
    (0x0A00, 0x0A7F, "Guru"),
    (0x0A80, 0x0AFF, "Gujr"),
    (0x0B00, 0x0B7F, "Orya"),
    (0x0B80, 0x0BFF, "Taml"),
    (0x0C00, 0x0C7F, "Telu"),
    (0x0C80, 0x0CFF, "Knda"),
    (0x0D00, 0x0D7F, "Mlym"),
    (0x0600, 0x06FF, "Arab"),
    (0x1C50, 0x1C7F, "Olck"),
    (0xABC0, 0xABFF, "Mtei"),
]
SCRIPT_TO_TTS = {
    "Deva": "hi-IN", "Beng": "bn-IN", "Guru": "pa-IN", "Gujr": "gu-IN", "Orya": "od-IN",
    "Taml": "ta-IN", "Telu": "te-IN", "Knda": "kn-IN", "Mlym": "ml-IN",
}


def script_counts(text: str) -> dict[str, int]:
    counts: dict[str, int] = {}
    for ch in text:
        if not ch.isalpha():
            continue
        cp = ord(ch)
        name = "Latn" if cp < 0x0250 else ""
        if not name:
            for lo, hi, script in _SCRIPT_RANGES:
                if lo <= cp <= hi:
                    name = script
                    break
        if not name:
            name = "Other"
        counts[name] = counts.get(name, 0) + 1
    return counts


def dominant_script(text: str) -> str:
    counts = script_counts(text)
    if not counts:
        return ""
    # Any Indic script wins over Latin when it is a real share of the text:
    # "आपका order confirm हो गया" is Hindi with English words, not English.
    indic = {k: v for k, v in counts.items() if k not in ("Latn", "Other")}
    if indic:
        best = max(indic, key=indic.get)
        if indic[best] >= 0.2 * sum(counts.values()):
            return best
    return max(counts, key=counts.get)


def strip_accents(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def default_voice_for(language: str, model: str = "bulbul:v4-flash") -> str:
    if model == "bulbul:v3":
        return DEFAULT_V3_VOICE.get(language) or "shubh"
    voices = voices_for(language, model)
    preferred = DEFAULT_V4_VOICE.get(language)
    if preferred in voices:
        return preferred
    return voices[0] if voices else "shubh_enhi_ads"
