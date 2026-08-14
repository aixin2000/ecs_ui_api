"""
数据库查询助手
封装 MySQL 连接，用于查询 UAT 环境的用户和流程数据。
"""

import pymysql
from contextlib import contextmanager
from typing import Optional


class DBHelper:
    """数据库查询助手"""

    # 默认数据库名（按环境区分）
    DB_WORKFLOW = "mg_workflow_uat"
    DB_USER = "mg_user_uat"
    DB_DRP = "drp_uat_db"

    def __init__(
        self,
        host: str = "pc-uf6pq495571b41e67.rwlb.rds.aliyuncs.com",
        user: str = "dms_all",
        password: str = "tP1PhXCGVzOF5wfR",
        charset: str = "utf8mb4",
        db_workflow: str = None,
        db_user: str = None,
        db_drp: str = None,
    ):
        self.host = host
        self.user = user
        self.password = password
        self.charset = charset
        self._db_workflow = db_workflow or self.DB_WORKFLOW
        self._db_user = db_user or self.DB_USER
        self._db_drp = db_drp or self.DB_DRP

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
        with self._conn(self._db_workflow) as conn:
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
        with self._conn(self._db_user) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT staff_code FROM md_staff WHERE staff_name = %s AND deleted = 0 LIMIT 1",
                (staff_name,),
            )
            row = cur.fetchone()
            cur.close()
            return row[0] if row else None

    def clear_employee_email(self, staff_code: str) -> bool:
        """清空员工邮箱 —— 解决 AD 域用户密码重置后仍被 AD 校验拦截的问题。
        操作库：drp_qa_db / drp_uat_db（用户主数据）。
        表优先级：employee → md_staff → md_employee → md_user（适配不同库结构）。"""
        with self._conn(self._db_drp) as conn:
            cur = conn.cursor()
            # employee 是 drp_qa_db/drp_uat_db 的主表（employee_no 列），
            # md_* 系列是 mg_user_uat/mg_user_qa 的表（staff_code 列）
            table_configs = [
                ("employee", "employee_no"),   # DRP 库主表
                ("md_staff", "staff_code"),     # mg_user 库
                ("md_employee", "staff_code"),
                ("md_user", "staff_code"),
            ]
            found_any = False
            for tbl, id_col in table_configs:
                try:
                    cur.execute(
                        f"SELECT email FROM {tbl} WHERE {id_col} = %s "
                        "AND email IS NOT NULL AND email != '' AND deleted IN (0, b'0') LIMIT 1",
                        (staff_code,),
                    )
                    row = cur.fetchone()
                    if row:
                        cur.execute(
                            f"UPDATE {tbl} SET email = '' WHERE {id_col} = %s AND deleted IN (0, b'0')",
                            (staff_code,),
                        )
                        conn.commit()
                        print(f"  🧹 已清空 {staff_code} 的邮箱（库: {self._db_drp}, 表: {tbl}, 原值: {row[0]}）")
                        cur.close()
                        return True
                    found_any = True
                except Exception as e:
                    # 表不存在或字段不匹配，继续尝试下一个
                    err_msg = str(e)
                    if "doesn't exist" in err_msg or "Unknown column" in err_msg:
                        continue
                    print(f"  ⚠️ 查询 {self._db_drp}.{tbl} 异常: {err_msg[:100]}")
            cur.close()

        if not found_any:
            print(f"  ⚠️ 未在 {self._db_drp} 中找到 {staff_code} 的邮箱记录（已尝试: {[t for t,_ in table_configs]}）")
        return False

    def get_bill_variables(self, bill_no: str) -> dict:
        """从 ext_ud_instance_order_form.variables_json 提取审批关键参数"""
        import json
        with self._conn(self._db_workflow) as conn:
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

    def search_staff(self, keyword: str, limit: int = 20) -> list[dict]:
        """模糊搜索员工（按姓名或工号），返回 [{staff_code, staff_name}, ...]"""
        with self._conn(self._db_user) as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT staff_code, staff_name FROM md_staff "
                "WHERE deleted = 0 AND (staff_name LIKE %s OR staff_code LIKE %s) "
                "ORDER BY staff_name LIMIT %s",
                (f"%{keyword}%", f"%{keyword}%", limit),
            )
            rows = cur.fetchall()
            cur.close()
            return list(rows)

    def is_instance_completed(self, instance_id: str) -> bool:
        """检查工作流实例是否已结束（act_ru_task 无活动任务 = 流程已完结）"""
        with self._conn(self._db_workflow) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT COUNT(*) FROM act_ru_task WHERE proc_inst_id_ = %s",
                (instance_id,),
            )
            row = cur.fetchone()
            cur.close()
            return row is not None and row[0] == 0

    def get_active_tasks(self, instance_id: str) -> list[dict]:
        """从 DB 直接查询 act_ru_task 中的活动任务（卡住排查兜底）。
        返回 [{id_, proc_inst_id_, task_def_key_, name_, assignee_}, ...]
        assignee_ 为 NULL 表示无办理人 = 卡住任务。"""
        with self._conn(self._db_workflow) as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT id_, proc_inst_id_, task_def_key_, name_, assignee_ "
                "FROM act_ru_task WHERE proc_inst_id_ = %s",
                (instance_id,),
            )
            rows = cur.fetchall()
            cur.close()
            return list(rows) if rows else []

    def get_bill_creator(self, bill_no: str, ecs_db: str) -> Optional[dict]:
        """通过单号在 ECS 业务库中查创建人。
        依次查询：apply_order（申请单报表）→ reimburse_order_report（报销单报表）
        → promotion_order_view（推广方案查询报表）→ reimburse_order（报销单）
        返回 {staff_code, staff_name} 或 None"""
        search_tables = [
            "apply_order",
            "reimburse_order_report",
            "promotion_order_view",
            "reimburse_order",
        ]
        with self._conn(ecs_db) as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            for tbl in search_tables:
                try:
                    cur.execute(
                        f"SELECT apply_user_no, apply_user_name FROM {tbl} "
                        "WHERE bill_no = %s AND deleted IN (0, b'0') LIMIT 1",
                        (bill_no,),
                    )
                    row = cur.fetchone()
                    if row and row.get("apply_user_no"):
                        cur.close()
                        return {
                            "staff_code": row["apply_user_no"],
                            "staff_name": row["apply_user_name"] or row["apply_user_no"],
                        }
                except Exception:
                    continue
            cur.close()
        return None

    def get_staff_info(self, staff_code: str) -> Optional[dict]:
        """通过工号查询员工完整信息"""
        with self._conn(self._db_user) as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT * FROM md_staff WHERE staff_code = %s AND deleted = 0 LIMIT 1",
                (staff_code,),
            )
            row = cur.fetchone()
            cur.close()
            return row or None

    def staff_has_dept(self, staff_code: str) -> bool:
        """检查员工是否有部门（dept_stru_id / dept_org_code / dept_org_name 任一非空即为有部门）"""
        with self._conn(self._db_user) as conn:
            cur = conn.cursor()
            cur.execute(
                "SELECT dept_stru_id, dept_org_code, dept_org_name "
                "FROM md_staff WHERE staff_code = %s AND deleted = 0 LIMIT 1",
                (staff_code,),
            )
            row = cur.fetchone()
            cur.close()
            if not row:
                return False
            # 任一部门字段非空即认为有部门
            return any(v for v in row)

    def get_staff_dept_summary(self, staff_code: str) -> Optional[dict]:
        """查询员工部门摘要信息，便于诊断日志"""
        with self._conn(self._db_user) as conn:
            cur = conn.cursor(pymysql.cursors.DictCursor)
            cur.execute(
                "SELECT staff_code, staff_name, dept_stru_id, dept_org_code, dept_org_name "
                "FROM md_staff WHERE staff_code = %s AND deleted = 0 LIMIT 1",
                (staff_code,),
            )
            row = cur.fetchone()
            cur.close()
            return row or None
