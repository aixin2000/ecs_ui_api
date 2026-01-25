import pytest
from pages.home_page import HomePage


@pytest.mark.smoke
def test_smoke(page):
    home = HomePage(page)
    home.open()
    assert home.get_title() == "Example Domain"
