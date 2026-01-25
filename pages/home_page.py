from pages.base_page import BasePage
from config.config import Config


class HomePage(BasePage):
    def open(self):
        self.navigate(Config.get_base_url())
