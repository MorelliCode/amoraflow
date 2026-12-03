import pytest

from config.templatetags.icons import icon


def test_no_class_attribute_when_no_class_is_given():
    assert "class" not in str(icon("xmark"))


def test_rejects_traversal_out_of_icon_directory():
    with pytest.raises(ValueError):
        icon("../secret")


def test_reject_absolute_path():
    with pytest.raises(ValueError):
        icon("/etc/password")


def test_escapes_quotes_in_class_name():
    assert "&#x27" in str(icon("xmark", "a'b"))
