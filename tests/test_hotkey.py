import pytest

from neo.ui.hotkey import parse


def test_parse():
    assert parse("ctrl+alt+space") == (3, 0x20)
    assert parse("Win + N") == (8, ord("N"))
    assert parse("shift+f12") == (4, 0x7B)


@pytest.mark.parametrize("text", ["space", "ctrl+", "hyper+n", "ctrl+ñ", ""])
def test_unknown(text):
    with pytest.raises(ValueError):
        parse(text)
