"""Compares words by how they sound: Greek and Cyrillic with the many ways to write them in Latin letters."""
import difflib
import re
from functools import lru_cache

from spotyt.recognize import words

# x stands for ξ, χ and h, because Greeklish writes x for both. S, Z and T are sh, zh and th
_LETTERS = {
    **dict(zip("αβγδεζηθικλμνξοπρστυφχω", "afgdeziTiklmnxoprstifxo")), "ψ": "ps",
    **dict(zip("абвгдежзиклмнопрстуфхцчшщыэіїґє", "abfgdeZziklmnoprstufxTxSSieiige")), "ц": "ts", "ю": "iu", "я": "ia", "ь": "", "ъ": "",
}
_GREEK_PAIRS = {"ου": "u", "ει": "i", "οι": "i", "αι": "e", "μπ": "b", "ντ": "d", "γκ": "g", "γγ": "g", "αυ": "af", "ευ": "ef"}
_LATIN = {
    "shch": "S", "sh": "S", "zh": "Z", "th": "T", "ch": "x", "kh": "x", "ks": "x", "ph": "f", "ou": "u", "oy": "u", "yu": "iu",
    "ei": "i", "oi": "i", "ai": "e", "mp": "b", "nt": "d", "gk": "g", "gg": "g", "au": "af", "eu": "ef",
    "h": "x", "y": "i", "j": "i", "w": "o", "c": "k", "v": "f",
}
_ACCENTS = {"ł": "l", "ø": "o", "đ": "d", "ı": "i", "æ": "ae", "œ": "oe"}  # words() removes all others
_DIGITS = {"3": "x", "8": "T"}  # Greeklish for ξ and θ, inside a word

def _replace(text, sounds):
    longest_first = sorted(sounds, key=len, reverse=True)
    return re.sub("|".join(longest_first), lambda found: sounds[found.group()], text)

@lru_cache(maxsize=1000)
def _sound(word):
    word = _replace(word, _ACCENTS)
    if word.isascii():
        sounds = _LATIN if word.isalpha() or word.isdigit() else {**_LATIN, **_DIGITS}
        sound = word if word.isdigit() else _replace(word, sounds)
    else:
        sound = _replace(word, {**_GREEK_PAIRS, **_LETTERS})
    return re.sub(r"([^\W\d])\1+", r"\1", sound)  # double letters

def _same_sound(word, other):
    """Between two alphabets there is no exact spelling, so longer words only have to be close"""
    sound, found = _sound(word), _sound(other)
    if sound == found:
        return bool(sound)
    return (word.isascii() != other.isascii() and len(sound) > 3
            and difflib.SequenceMatcher(None, sound, found).ratio() >= 0.8)

def sound_share(wanted, found):
    """
    How many of the wanted words were found, 0 to 1. Without another alphabet it has to be all of them, because then
    a missing word is a different title
    """
    wanted, found = set(words(wanted)), words(found)
    pairs = {word: [other for other in found if _same_sound(word, other)] for word in wanted}
    share = sum(map(bool, pairs.values())) / len(wanted) if wanted else 0
    other_alphabet = any(word.isascii() != other.isascii() for word, others in pairs.items() for other in others)
    return share if other_alphabet or share == 1 else 0

def has_known_sounds(text):
    """False for other alphabets, such as Japanese or Arabic"""
    return all(_sound(word).isascii() for word in words(text))
