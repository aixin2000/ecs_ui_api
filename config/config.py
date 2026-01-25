import os


class Config:
    ENV = os.getenv("ENV", "qa")

    BASE_URLS = {
        "qa": "https://example.com",
        "prod": "https://example.com"
    }

    @classmethod
    def get_base_url(cls):
        return cls.BASE_URLS.get(cls.ENV)
