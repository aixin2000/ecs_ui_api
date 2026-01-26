from api.users_api import UsersAPI


def test_get_users():
    users_api = UsersAPI()
    response = users_api.get_users()

    assert response.status_code == 200
    assert len(response.json()) > 0
