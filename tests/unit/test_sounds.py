"""Titles and artists written in another alphabet."""
import pytest

from tests.support.modules import load

sounds = load("sounds")


@pytest.mark.parametrize("wanted, found", [
    ("Paidi Tis Nixtas", "Mani - Παιδί Της Νύχτας"),
    ("Michalis Stavroulakis", "Μιχάλης Σταυρουλάκης"),
    ("Tha Fytepso Ena Vouno", "Θα φυτέψω ένα βουνό"),
    ("8a futepsw ena vouno", "Θα φυτέψω ένα βουνό"),
    ("3ilosan", "ξηλώσαν"),
    ("Mpatsoi", "μπάτσοι"),
    ("Ξημερώνει", "Ksimeronei"),
    ("Kino", "Кино"),
    ("Группа крови", "Gruppa krovi"),
    ("Хорошо", "Khorosho"),
    ("Щука", "Shchuka"),
    ("Perly I Lotry", "Perły i Łotry"),
    ("Mpatsoi moy", "Batsoi mou"),
    ("Song", "The Song"),
])
def test_same_sound(wanted, found):
    assert sounds.sound_share(wanted, found) >= 0.75


@pytest.mark.parametrize("wanted, found", [
    ("ΖΟΝΤΙΑΚ", "Altair"),
    ("Paidi Tis Nixtas", "Θα φυτέψω ένα βουνό"),
    ("Pesnya", "Кино"),
    ("Ena", "Δύο"),
    ("Fortunate Song", "Fortunate Son"),
    ("I Want You Back", "I Want You"),
    ("The Word", "ザ・ワード"),
    ("3", "x"),
    ("", "Song"),
    ("Song", ""),
    (None, None),
])
def test_different_sound(wanted, found):
    assert sounds.sound_share(wanted, found) < 0.75


@pytest.mark.parametrize("text, known", [
    ("Song 1", True), ("Πέτα Τα", True), ("Группа", True), ("Łotry", True), ("ザ・ワード", False), ("حب", False), ("", True)])
def test_known_sounds(text, known):
    assert sounds.has_known_sounds(text) is known
