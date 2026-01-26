from api.users_api import UsersAPI
from pages.home_page import HomePage


def test_user_data_via_api_and_ui(page):
    # Step 1: Get data from API
    users_api = UsersAPI()
    response = users_api.get_users()

    assert response.status_code == 200

    users = response.json()
    first_user = users[0]

    # Step 2: Use API data (simulated flow)
    # In real systems, this could be user email, id, order id, etc.
    assert "email" in first_user

    # Step 3: Open UI and validate page is accessible
    home_page = HomePage(page)
    home_page.open()

    assert home_page.get_title() == "Example Domain"
