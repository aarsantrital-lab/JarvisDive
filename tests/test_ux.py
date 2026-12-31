import pytest

from jarvis import grounding, router
from jarvis.features import match
from jarvis.screen_actions import HOME


@pytest.mark.parametrize("said, action", [("clear all the numbers", "hide_numbers"), ("open 2,048 game", "open_url"), ("open the 2048 game", "open_url")])
def test_phrases(said, action):
    assert match(said).action == action


def test_tab_heard_as_time():
    assert router.respell("Switch to the first time") == "Switch to the first tab"


def test_articles_do_not_hide_an_exact_label():
    assert grounding.score("choose owner", "Choose an owner") == 4


@pytest.mark.parametrize("said, site", [("the youtube logo", "youtube"), ("youtube home page", "youtube"), ("homepage", None), ("the logo", None)])
def test_home_names(said, site):
    assert HOME.fullmatch(said)[1] == site


def test_home_leaves_other_targets():
    assert not HOME.fullmatch("home") and not HOME.fullmatch("the logo design course")
