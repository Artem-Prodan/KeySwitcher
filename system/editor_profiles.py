"""Narrow experimental UIA profiles; no capability probe performs a write."""
import re


_SEARCH_PROCESSES = frozenset({
    "searchapp.exe", "searchui.exe", "searchhost.exe",
    "startmenuexperiencehost.exe", "explorer.exe",
})
_DISCORD_PROCESSES = frozenset({"discord.exe", "discordptb.exe", "discordcanary.exe"})
_DISCORD_CLASS = re.compile(r"slateTextArea_[A-Za-z0-9_-]+\Z")


def candidate_profile(control_class):
    """Identify a candidate from class metadata, not user content."""
    if control_class == "class Ui::InputField::Inner":
        return "telegram"
    if control_class == "RichEditBox":
        return "windows_search"
    if control_class == "TextBox":
        return "explorer_address"
    tokens = (control_class or "").split()
    if (any(_DISCORD_CLASS.fullmatch(token) for token in tokens)
            and any(token.startswith("editor_") for token in tokens)
            and any(token.startswith("markup_") for token in tokens)):
        return "discord"
    return None


def experimental_profile(control_class, executable, control_type):
    """Require both a known application family and a focused Edit provider."""
    if control_type != 50004:
        return None
    profile = candidate_profile(control_class)
    executable = executable.casefold()
    allowed = {
        "telegram": {"telegram.exe"},
        "discord": _DISCORD_PROCESSES,
        "windows_search": _SEARCH_PROCESSES,
        "explorer_address": {"explorer.exe"},
    }
    return profile if profile and executable in allowed[profile] else None
