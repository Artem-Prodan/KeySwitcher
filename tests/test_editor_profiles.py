import pytest
from system.editor_profiles import candidate_profile, experimental_profile


@pytest.mark.parametrize('cls,exe,expected', [
    ('class Ui::InputField::Inner', 'Telegram.exe', 'telegram'),
    ('markup_ku1OHH editor_SHcSVi slateTextArea_q99V_-', 'Discord.exe', 'discord'),
    ('editor_new slateTextArea_new markup_new', 'DiscordPTB.exe', 'discord'),
    ('RichEditBox', 'SearchApp.exe', 'windows_search'),
    ('RichEditBox', 'SearchHost.exe', 'windows_search'),
    ('TextBox', 'explorer.exe', 'explorer_address'),
    ('RichEditBox', 'other.exe', None),
    ('TextBox', 'notepad.exe', None),
    ('class Ui::InputField::Inner', 'chrome.exe', None),
    ('slateTextArea_new', 'discord.exe', None),
    ('Edit', 'explorer.exe', None),
    ('ProseMirror', 'discord.exe', None),
    ('', 'discord.exe', None),
])
def test_profiles_require_class_and_process(cls, exe, expected):
    assert experimental_profile(cls, exe, 50004) == expected


def test_non_edit_type_is_not_eligible():
    assert candidate_profile('RichEditBox') == 'windows_search'
    assert experimental_profile('RichEditBox', 'SearchApp.exe', 50030) is None


def test_discord_candidate_requires_exact_process_and_type():
    cls = "markup_a editor_b slateTextArea_c"
    assert candidate_profile(cls) == "discord"
    assert experimental_profile(cls, "discord.exe", 50004) == "discord"
    assert experimental_profile(cls, "discordcanary.exe", 50004) == "discord"
    assert experimental_profile(cls, "other.exe", 50004) is None
    assert experimental_profile(cls, "discord.exe", 50030) is None
