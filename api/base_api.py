import requests


class BaseAPI:
    def __init__(self, base_url: str):
        self.base_url = base_url

    def get(self, endpoint: str, headers=None, params=None):
        return requests.get(
            url=f"{self.base_url}{endpoint}",
            headers=headers,
            params=params
        )

    def post(self, endpoint: str, headers=None, json=None):
        return requests.post(
            url=f"{self.base_url}{endpoint}",
            headers=headers,
            json=json
        )
