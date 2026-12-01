"""OCR Engine Configuration.

This module holds OCR-related settings and configuration for the exam system.
Settings include OCR accuracy thresholds, engine parameters, and session mapping.
"""

# OCR Accuracy threshold for flagging entries requiring manual review
OCR_ACCURACY_THRESHOLD = 0.70  # 70%

# Overall accuracy target for golden PDF test gate
GOLDEN_PDF_ACCURACY_TARGET = 0.95  # 95%

# Session mapping configuration
SESSIONS = {
    "MORNING": "Morning",
    "AFTERNOON": "Afternoon",
}

# Session time boundaries
SESSION_BOUNDARIES = {
    "MORNING": ("00:00", "12:00"),  # before 12:00 PM
    "AFTERNOON": ("12:00", "23:59"),  # 12:00 PM onward
}

# Session name aliases for parsing
MORNING_ALIASES = {"FN", "FORENOON", "MORNING"}
AFTERNOON_ALIASES = {"AN", "AFTERNOON", "NOON"}
