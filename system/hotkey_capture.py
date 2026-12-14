"""Pure helpers for recording Windows virtual-key combinations."""
MODIFIER_VKS = {
    "ctrl": (0x11, 0xA2, 0xA3),
    "shift": (0x10, 0xA0, 0xA1),
    "alt": (0x12, 0xA4, 0xA5),
    "win": (0x5B, 0x5C),
}
MODIFIER_KEYS = frozenset(vk for keys in MODIFIER_VKS.values() for vk in keys)


def capture_combination(key, is_pressed):
    """Return modifiers and a VK string, or None for an incomplete chord."""
    if not 1 <= key <= 254 or key in MODIFIER_KEYS:
        return None
    modifiers = [name for name, keys in MODIFIER_VKS.items()
                 if any(is_pressed(vk) for vk in keys)]
    if not modifiers:
        return None
    return modifiers, f"0x{key:02X}"
