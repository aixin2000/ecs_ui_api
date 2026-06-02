"""
ECS 认证模块
提供登录 / 登出 / 用户信息 / 修改密码等接口封装。
"""

import allure
from api.base_api import BaseAPI


class ECSAuth(BaseAPI):
    """ECS 费控平台认证客户端"""

    def login(
        self,
        employee_no: str,
        password: str,
        belong_type: str = "ECS_LOGIN_USERS",
        callback_type: str = "ECS",
    ) -> dict:
        """
        用户登录

        Args:
            employee_no: 员工号
            password: 密码
            belong_type: 登录类型（ECS_LOGIN_USERS）
            callback_type: 回调类型（ECS）

        Returns:
            API 响应 JSON dict
        """
        with allure.step(f"登录: {employee_no}"):
            resp = self.post(
                "/mg/drp-user-api/userAccount/login",
                json={
                    "employeeNo": employee_no,
                    "password": password,
                    "callbackType": callback_type,
                    "belongType": belong_type,
                },
            )
            data = resp.json()

            # 登录成功后，token 通过 Set-Cookie 自动存储到 session
            if data.get("code") in (200, 600):
                allure.attach(
                    f"登录成功，token: {self.session.cookies.get('x-token', 'N/A')[:20]}...",
                    name="Login Result",
                    attachment_type=allure.attachment_type.TEXT,
                )

            return data

    def logout(self) -> dict:
        """用户登出"""
        resp = self.get("/mg/drp-user-api/userAccount/logout")
        return resp.json()

    def get_user_info(self) -> dict:
        """获取当前登录用户信息"""
        resp = self.get("/mg/drp-user-api/userAccount/getUserInfo")
        return resp.json()

    def change_password(self, old_pwd: str, new_pwd: str) -> dict:
        """修改密码"""
        resp = self.put(
            "/mg/drp-user-api/userAccount/changePassWord",
            json={"oldPassword": old_pwd, "newPassword": new_pwd},
        )
        return resp.json()

    @property
    def is_logged_in(self) -> bool:
        """检查是否已登录（有 x-token cookie）"""
        return bool(self.session.cookies.get("x-token"))

    @property
    def token(self) -> str:
        """获取当前 x-token"""
        return self.session.cookies.get("x-token", "")
