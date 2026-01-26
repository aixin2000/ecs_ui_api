from api.base_api import BaseAPI


class UsersAPI(BaseAPI):
    def __init__(self):
        super().__init__("https://jsonplaceholder.typicode.com")

    def get_users(self):
        return self.get("/users")
