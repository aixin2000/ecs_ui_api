"""
数据库查询助手
封装 MySQL 连接，用于查询 UAT 环境的用户和流程数据。
"""

import pymysql
from contextlib import contextmanager
from typing import Optional


class DBHelper:
    """数据库查询助手"""

    def __init__(
        self,
        host: str = "pc-uf6pq495571b41e67.rwlb.rds.aliyuncs.com",
        user: str = "dms_all",
        password: str = "tP1PhXCGVzOF5wfR",
        charset: str = "utf8mb4",
    ):
        self.host = host
        self.user = user
        self.password = password
        self.charset = charset

    @contextmanager
    def _conn(self, database: str):
        conn = pymysql.connect(
            host=self.host,
            user=self.user,
            password=self.password,
            database=database,
            charset=self.charset,
            connect_timeout=10,
        )
        try:
            yield conn
        finally:
            conn.close()

    def get_proc_ins_id(self, bill_no: str) -> Optional[str]:
        """通过单据号查询流程实例 ID (procInsId)"""
        with self._conn("mg_workflow_uat") as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT instance_id FROM ext_ud_instance_order_form WHERE form_order_no = %s",
                (bill_no,),
            )
            row = cur.fetchone()
            cur.close()
            return row[0] if row else None

    def get_staff_code_by_name(self, staff_name: str) -> Optional[str]:
        """通过员工姓名查询工号 (staff_code)"""
        with self._conn("mg_user_uat") as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT staff_code FROM md_staff WHERE staff_name = %s AND deleted = 0 LIMIT 1",
                (staff_name,),
            )
            row = cur.fetchone()
            cur.close()
            return row[0] if row else None

    def get_bill_variables(self, bill_no: str) -> dict:
        """从 ext_ud_instance_order_form.variables_json 提取审批关键参数"""
        import json
        with self._conn("mg_workflow_uat") as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT variables_json, proc_def_key FROM ext_ud_instance_order_form WHERE form_order_no = %s",
                (bill_no,),
            )
            row = cur.fetchone()
            cur.close()
            if not row or not row[0]:
                return {}
            try:
                v = json.loads(row[0]) if isinstance(row[0], str) else row[0]
            except (json.JSONDecodeError, TypeError):
                return {}
            return {
                "feeTypeCode": v.get("feeTypeCode", ""),
                "reimburseTypeCode": v.get("reimburseTypeCode", ""),
                "orderType": v.get("orderType", ""),
                "procDefKey": row[1] or "",
            }

    def get_staff_info(self, staff_code: str) -> Optional[dict]:
        """通过工号查询员工完整信息"""
        with self._conn("mg_user_uat") as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT * FROM md_staff WHERE staff_code = %s AND deleted = 0 LIMIT 1",
                (staff_code,),
            )
            row = cur.fetchone()
            cur.close()
            return row or None
