"""EnterpriseSDK — 企业系统模拟数据层。

完全参考 Agentic Search Qwen 的 enterprise_sdk.py 实现。
提供 HR、Finance、Project、Wiki 四个企业子系统的模拟 API。
"""

from typing import Any

from src.tools.base import ToolDefinition


class EnterpriseSDK:
    def __init__(self):
        self._init_hr_data()
        self._init_finance_data()
        self._init_project_data()
        self._init_wiki_data()

    def _init_hr_data(self):
        self.employees = [
            {"id": "E001", "name": "张三", "department": "技术部", "position": "高级工程师", "email": "zhangsan@company.com", "phone": "13800001001", "hire_date": "2020-03-15", "salary": 35000, "status": "在职"},
            {"id": "E002", "name": "李四", "department": "技术部", "position": "架构师", "email": "lisi@company.com", "phone": "13800001002", "hire_date": "2019-01-10", "salary": 45000, "status": "在职"},
            {"id": "E003", "name": "王五", "department": "产品部", "position": "产品经理", "email": "wangwu@company.com", "phone": "13800001003", "hire_date": "2021-06-20", "salary": 30000, "status": "在职"},
            {"id": "E004", "name": "赵六", "department": "市场部", "position": "市场总监", "email": "zhaoliu@company.com", "phone": "13800001004", "hire_date": "2018-09-01", "salary": 40000, "status": "在职"},
            {"id": "E005", "name": "孙七", "department": "财务部", "position": "财务经理", "email": "sunqi@company.com", "phone": "13800001005", "hire_date": "2022-02-14", "salary": 32000, "status": "在职"},
            {"id": "E006", "name": "周八", "department": "技术部", "position": "前端工程师", "email": "zhouba@company.com", "phone": "13800001006", "hire_date": "2023-04-01", "salary": 25000, "status": "在职"},
            {"id": "E007", "name": "吴九", "department": "产品部", "position": "UI设计师", "email": "wujiu@company.com", "phone": "13800001007", "hire_date": "2023-08-15", "salary": 22000, "status": "在职"},
            {"id": "E008", "name": "郑十", "department": "技术部", "position": "测试工程师", "email": "zhengshi@company.com", "phone": "13800001008", "hire_date": "2024-01-10", "salary": 20000, "status": "实习"},
        ]
        self.leave_records = [
            {"id": "L001", "employee_id": "E001", "employee_name": "张三", "type": "年假", "start_date": "2026-04-10", "end_date": "2026-04-12", "days": 3, "status": "已批准"},
            {"id": "L002", "employee_id": "E003", "employee_name": "王五", "type": "病假", "start_date": "2026-04-15", "end_date": "2026-04-15", "days": 1, "status": "已批准"},
            {"id": "L003", "employee_id": "E006", "employee_name": "周八", "type": "事假", "start_date": "2026-04-20", "end_date": "2026-04-20", "days": 1, "status": "待审批"},
        ]
        self.org_chart = {
            "CEO": {"name": "陈总", "subordinates": ["技术部", "产品部", "市场部", "财务部"]},
            "技术部": {"manager": "李四", "members": ["张三", "周八", "郑十"], "headcount": 4},
            "产品部": {"manager": "王五", "members": ["吴九"], "headcount": 2},
            "市场部": {"manager": "赵六", "members": [], "headcount": 1},
            "财务部": {"manager": "孙七", "members": [], "headcount": 1},
        }

    def _init_finance_data(self):
        self.payments = [
            {"id": "P001", "type": "支出", "amount": 85000, "category": "云服务", "department": "技术部", "date": "2026-04-01", "description": "AWS月度费用", "status": "已支付"},
            {"id": "P002", "type": "支出", "amount": 15000, "category": "软件许可", "department": "技术部", "date": "2026-04-03", "description": "JetBrains年费", "status": "已支付"},
            {"id": "P003", "type": "支出", "amount": 28500, "category": "办公设备", "department": "技术部", "date": "2026-04-08", "description": "新员工MacBook Pro", "status": "已支付"},
            {"id": "P004", "type": "支出", "amount": 50000, "category": "市场推广", "department": "市场部", "date": "2026-04-05", "description": "百度SEM投放", "status": "已支付"},
            {"id": "P005", "type": "支出", "amount": 32000, "category": "市场推广", "department": "市场部", "date": "2026-04-10", "description": "抖音信息流广告", "status": "已支付"},
            {"id": "P006", "type": "支出", "amount": 12000, "category": "差旅费", "department": "产品部", "date": "2026-04-12", "description": "客户拜访出差", "status": "已支付"},
            {"id": "P007", "type": "支出", "amount": 18000, "category": "培训费", "department": "技术部", "date": "2026-04-15", "description": "外部技术培训", "status": "已支付"},
            {"id": "P008", "type": "支出", "amount": 5000, "category": "办公用品", "department": "财务部", "date": "2026-04-18", "description": "季度办公用品采购", "status": "已支付"},
            {"id": "P009", "type": "支出", "amount": 45000, "category": "外包服务", "department": "技术部", "date": "2026-04-20", "description": "UI设计外包", "status": "已支付"},
            {"id": "P010", "type": "收入", "amount": 500000, "category": "项目收入", "department": "产品部", "date": "2026-04-02", "description": "智能客服系统V2项目一期款", "status": "已到账"},
            {"id": "P011", "type": "收入", "amount": 300000, "category": "项目收入", "department": "技术部", "date": "2026-04-05", "description": "数据分析平台项目尾款", "status": "已到账"},
            {"id": "P012", "type": "收入", "amount": 200000, "category": "SaaS订阅", "department": "产品部", "date": "2026-04-10", "description": "Q2 SaaS订阅收入", "status": "已到账"},
            {"id": "P013", "type": "收入", "amount": 150000, "category": "咨询服务", "department": "技术部", "date": "2026-04-15", "description": "技术咨询服务费", "status": "已到账"},
            {"id": "P014", "type": "支出", "amount": 22000, "category": "云服务", "department": "技术部", "date": "2026-04-22", "description": "CDN带宽费用", "status": "已支付"},
            {"id": "P015", "type": "支出", "amount": 8000, "category": "福利费", "department": "全体员工", "date": "2026-04-25", "description": "团建活动费用", "status": "已支付"},
            {"id": "P016", "type": "收入", "amount": 80000, "category": "项目收入", "department": "市场部", "date": "2026-04-18", "description": "品牌营销项目", "status": "已到账"},
            {"id": "P017", "type": "支出", "amount": 16000, "category": "法律咨询", "department": "财务部", "date": "2026-04-28", "description": "合同审查费用", "status": "已支付"},
            {"id": "P018", "type": "支出", "amount": 35000, "category": "服务器", "department": "技术部", "date": "2026-04-30", "description": "服务器扩容", "status": "已支付"},
        ]
        self.transactions = [
            {"id": "T001", "type": "收款", "amount": 500000, "counterparty": "客户A科技有限公司", "date": "2026-04-02", "status": "已完成"},
            {"id": "T002", "type": "付款", "amount": 85000, "counterparty": "Amazon Web Services", "date": "2026-04-01", "status": "已完成"},
            {"id": "T003", "type": "收款", "amount": 300000, "counterparty": "客户B数据集团", "date": "2026-04-05", "status": "已完成"},
            {"id": "T004", "type": "付款", "amount": 50000, "counterparty": "百度时代网络", "date": "2026-04-05", "status": "已完成"},
            {"id": "T005", "type": "收款", "amount": 200000, "counterparty": "SaaS客户订阅汇总", "date": "2026-04-10", "status": "已完成"},
            {"id": "T006", "type": "付款", "amount": 32000, "counterparty": "字节跳动", "date": "2026-04-10", "status": "已完成"},
            {"id": "T007", "type": "付款", "amount": 28500, "counterparty": "Apple Store", "date": "2026-04-08", "status": "已完成"},
            {"id": "T008", "type": "收款", "amount": 150000, "counterparty": "客户C制造集团", "date": "2026-04-15", "status": "已完成"},
            {"id": "T009", "type": "付款", "amount": 18000, "counterparty": "极客时间", "date": "2026-04-15", "status": "已完成"},
            {"id": "T010", "type": "收款", "amount": 80000, "counterparty": "客户D品牌公司", "date": "2026-04-18", "status": "已完成"},
            {"id": "T011", "type": "付款", "amount": 45000, "counterparty": "设计外包工作室", "date": "2026-04-20", "status": "已完成"},
            {"id": "T012", "type": "付款", "amount": 22000, "counterparty": "阿里云CDN", "date": "2026-04-22", "status": "已完成"},
            {"id": "T013", "type": "付款", "amount": 12000, "counterparty": "出差报销-王五", "date": "2026-04-12", "status": "已完成"},
            {"id": "T014", "type": "付款", "amount": 15000, "counterparty": "JetBrains s.r.o.", "date": "2026-04-03", "status": "已完成"},
            {"id": "T015", "type": "付款", "amount": 8000, "counterparty": "团建活动公司", "date": "2026-04-25", "status": "已完成"},
            {"id": "T016", "type": "付款", "amount": 16000, "counterparty": "律师事务所", "date": "2026-04-28", "status": "已完成"},
            {"id": "T017", "type": "付款", "amount": 5000, "counterparty": "办公用品供应商", "date": "2026-04-18", "status": "已完成"},
            {"id": "T018", "type": "付款", "amount": 35000, "counterparty": "服务器供应商", "date": "2026-04-30", "status": "已完成"},
        ]
        self.budgets = [
            {"id": "B001", "department": "技术部", "year": 2026, "budget": 2000000, "spent": 850000, "remaining": 1150000, "categories": {"云服务": 600000, "人力": 1000000, "设备": 200000, "培训": 200000}},
            {"id": "B002", "department": "产品部", "year": 2026, "budget": 800000, "spent": 320000, "remaining": 480000, "categories": {"人力": 500000, "调研": 150000, "外包": 150000}},
            {"id": "B003", "department": "市场部", "year": 2026, "budget": 1200000, "spent": 520000, "remaining": 680000, "categories": {"线上推广": 600000, "线下活动": 300000, "品牌建设": 300000}},
            {"id": "B004", "department": "财务部", "year": 2026, "budget": 300000, "spent": 95000, "remaining": 205000, "categories": {"审计": 100000, "法律": 100000, "办公": 100000}},
            {"id": "B005", "department": "行政部", "year": 2026, "budget": 400000, "spent": 180000, "remaining": 220000, "categories": {"办公": 200000, "福利": 200000}},
        ]
        self.invoices = [
            {"id": "INV001", "type": "支出", "amount": 85000, "vendor": "AWS", "date": "2026-04-01", "status": "已付款", "department": "技术部"},
            {"id": "INV002", "type": "收入", "amount": 500000, "client": "A科技有限公司", "date": "2026-04-02", "status": "已收款", "department": "产品部"},
            {"id": "INV003", "type": "支出", "amount": 50000, "vendor": "百度", "date": "2026-04-05", "status": "已付款", "department": "市场部"},
            {"id": "INV004", "type": "收入", "amount": 300000, "client": "B数据集团", "date": "2026-04-05", "status": "已收款", "department": "技术部"},
        ]
        self.expenses = [
            {"id": "EXP001", "employee": "王五", "department": "产品部", "amount": 12000, "category": "差旅", "date": "2026-04-12", "status": "已报销"},
            {"id": "EXP002", "employee": "张三", "department": "技术部", "amount": 3500, "category": "交通", "date": "2026-04-14", "status": "已报销"},
            {"id": "EXP003", "employee": "赵六", "department": "市场部", "amount": 8000, "category": "招待", "date": "2026-04-16", "status": "待审批"},
        ]

    def _init_project_data(self):
        self.projects = [
            {"id": "P001", "name": "智能客服系统V2", "department": "技术部", "lead": "张三", "status": "进行中", "start_date": "2026-01-15", "end_date": "2026-08-30", "budget": 500000, "progress": "65%", "description": "基于大模型的智能客服系统升级，支持多轮对话和意图识别"},
            {"id": "P002", "name": "数据分析平台3.0", "department": "技术部", "lead": "李四", "status": "进行中", "start_date": "2026-02-01", "end_date": "2026-06-30", "budget": 800000, "progress": "80%", "description": "实时数据分析平台，支持多数据源接入和可视化大屏"},
            {"id": "P003", "name": "移动端APP改版", "department": "产品部", "lead": "王五", "status": "进行中", "start_date": "2026-03-01", "end_date": "2026-07-15", "budget": 350000, "progress": "40%", "description": "移动端APP UI/UX全面改版，提升用户体验"},
            {"id": "P004", "name": "品牌升级计划", "department": "市场部", "lead": "赵六", "status": "已完成", "start_date": "2025-10-01", "end_date": "2026-03-31", "budget": 600000, "progress": "100%", "description": "企业品牌形象升级，包括LOGO、官网、宣传物料"},
            {"id": "P005", "name": "财务系统迁移", "department": "财务部", "lead": "孙七", "status": "规划中", "start_date": "2026-06-01", "end_date": "2026-12-31", "budget": 200000, "progress": "10%", "description": "财务系统从用友迁移到SAP"},
        ]
        self.milestones = [
            {"id": "M001", "project_id": "P001", "name": "需求评审完成", "date": "2026-02-01", "status": "已完成"},
            {"id": "M002", "project_id": "P001", "name": "MVP版本上线", "date": "2026-05-15", "status": "进行中"},
            {"id": "M003", "project_id": "P001", "name": "正式版发布", "date": "2026-08-30", "status": "未开始"},
            {"id": "M004", "project_id": "P002", "name": "核心功能开发完成", "date": "2026-04-30", "status": "已完成"},
        ]

    def _init_wiki_data(self):
        self.policies = [
            {"id": "W001", "title": "远程办公政策", "category": "policies", "summary": "员工每周可申请最多2天远程办公，需提前1天在系统提交申请，部门负责人审批。远程办公期间需保持在线，参加所有必要的线上会议。"},
            {"id": "W002", "title": "报销流程规范", "category": "policies", "summary": "报销需在费用发生后30天内提交，附原始发票。单笔500元以下由部门负责人审批，500元以上需财务总监审批，5000元以上需CEO审批。"},
            {"id": "W003", "title": "代码审查规范", "category": "policies", "summary": "所有代码合并到主分支前必须经过至少1名高级工程师的Code Review。审查重点：代码规范、安全性、性能、可维护性。紧急修复可简化流程但需事后补审。"},
            {"id": "W004", "title": "新员工入职流程", "category": "policies", "summary": "入职前一天HR发送欢迎邮件和设备清单。入职当天：HR办理入职手续(1h)→部门负责人介绍团队(0.5h)→IT配置开发环境(2h)→导师分配→为期2周的入职培训。"},
            {"id": "W005", "title": "数据安全管理规定", "category": "policies", "summary": "客户数据严禁存储在个人设备。生产环境访问需双因素认证。数据导出需审批，敏感数据需脱敏处理。离职员工账号在最后工作日当天18:00前注销。"},
        ]
        self.tech_docs = [
            {"id": "T001", "title": "微服务架构设计指南", "category": "tech_docs", "summary": "服务拆分原则：按业务领域拆分，每个服务独立部署。服务间通信优先使用gRPC。API网关统一鉴权和限流。配置管理使用Nacos。监控使用Prometheus+Grafana。"},
            {"id": "T002", "title": "CI/CD流水线配置", "category": "tech_docs", "summary": "代码提交→自动构建→单元测试→代码扫描→容器镜像构建→部署到测试环境→集成测试→部署到生产环境。使用GitHub Actions + ArgoCD。"},
            {"id": "T003", "title": "API设计规范", "category": "tech_docs", "summary": "RESTful API设计：使用复数名词、版本号在URL中(/v1/)、统一响应格式{code, message, data}、分页参数(page, size)、认证使用JWT Bearer Token。"},
        ]

    def get_systems(self) -> dict[str, Any]:
        return {
            "systems": [
                {
                    "name": "hr",
                    "description": "人力资源管理系统 — 员工信息、组织架构、请假记录",
                    "actions": [
                        {"name": "search_employees", "description": "按姓名/部门/职位搜索员工", "params": {"keyword": "搜索关键词", "department": "部门筛选(可选)"}},
                        {"name": "get_employee", "description": "获取指定员工详细信息", "params": {"employee_id": "员工ID"}},
                        {"name": "get_org_chart", "description": "获取组织架构图", "params": {}},
                        {"name": "get_leave_records", "description": "获取请假记录", "params": {"employee_id": "员工ID(可选)", "status": "状态筛选(可选)"}},
                    ],
                },
                {
                    "name": "finance",
                    "description": "财务管理系统 — 支付流水、交易记录、预算、发票、费用报销",
                    "actions": [
                        {"name": "get_payments", "description": "查询支付/收入流水", "params": {"type": "类型(收入/支出)", "department": "部门(可选)", "start_date": "开始日期(可选)", "end_date": "结束日期(可选)"}},
                        {"name": "get_transactions", "description": "查询交易流水", "params": {"type": "类型(收款/付款)", "start_date": "开始日期(可选)", "end_date": "结束日期(可选)"}},
                        {"name": "get_budget", "description": "查询部门预算", "params": {"department": "部门名称(可选)", "year": "年份(可选)"}},
                        {"name": "get_invoices", "description": "查询发票记录", "params": {"type": "类型(收入/支出)", "status": "状态(可选)"}},
                        {"name": "get_expenses", "description": "查询费用报销", "params": {"status": "状态(可选)", "department": "部门(可选)"}},
                    ],
                },
                {
                    "name": "project",
                    "description": "项目管理系统 — 项目信息、进度、里程碑",
                    "actions": [
                        {"name": "search_projects", "description": "搜索项目", "params": {"keyword": "搜索关键词", "status": "状态筛选(可选)"}},
                        {"name": "get_project", "description": "获取项目详情", "params": {"project_id": "项目ID"}},
                        {"name": "get_milestones", "description": "获取项目里程碑", "params": {"project_id": "项目ID(可选)"}},
                    ],
                },
                {
                    "name": "wiki",
                    "description": "企业知识库 — 公司政策、技术文档",
                    "actions": [
                        {"name": "search_policies", "description": "搜索公司政策", "params": {"keyword": "搜索关键词"}},
                        {"name": "search_tech_docs", "description": "搜索技术文档", "params": {"keyword": "搜索关键词"}},
                        {"name": "get_all_categories", "description": "获取所有文档分类", "params": {}},
                    ],
                },
            ]
        }

    def call(self, system: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = params or {}
        if system == "hr":
            return self._call_hr(action, params)
        if system == "finance":
            return self._call_finance(action, params)
        if system == "project":
            return self._call_project(action, params)
        if system == "wiki":
            return self._call_wiki(action, params)
        return {"status": "error", "error": f"Unknown system: {system}"}

    def _call_hr(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "search_employees":
            keyword = params.get("keyword", "").lower()
            dept = params.get("department", "").lower()
            results = []
            for emp in self.employees:
                if keyword and keyword not in emp["name"].lower() and keyword not in emp["position"].lower():
                    continue
                if dept and dept not in emp["department"].lower():
                    continue
                results.append(emp)
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_employee":
            emp_id = params.get("employee_id", "")
            for emp in self.employees:
                if emp["id"] == emp_id:
                    return {"status": "success", "action": action, "result": emp}
            return {"status": "error", "error": f"Employee {emp_id} not found"}
        elif action == "get_org_chart":
            return {"status": "success", "action": action, "result": self.org_chart}
        elif action == "get_leave_records":
            emp_id = params.get("employee_id", "")
            status = params.get("status", "")
            results = self.leave_records
            if emp_id:
                results = [r for r in results if r["employee_id"] == emp_id]
            if status:
                results = [r for r in results if r["status"] == status]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        return {"status": "error", "error": f"Unknown action: {action}"}

    def _call_finance(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "get_payments":
            pay_type = params.get("type", "")
            department = params.get("department", "")
            results = self.payments
            if pay_type:
                results = [p for p in results if p["type"] == pay_type]
            if department:
                results = [p for p in results if p["department"] == department]
            total = sum(p["amount"] for p in results)
            return {"status": "success", "action": action, "count": len(results), "total_amount": total, "results": results}
        elif action == "get_transactions":
            tx_type = params.get("type", "")
            results = self.transactions
            if tx_type:
                results = [t for t in results if t["type"] == tx_type]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_budget":
            dept = params.get("department", "")
            results = self.budgets
            if dept:
                results = [b for b in results if dept in b["department"]]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_invoices":
            inv_type = params.get("type", "")
            results = self.invoices
            if inv_type:
                results = [inv for inv in results if inv["type"] == inv_type]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_expenses":
            results = self.expenses
            dept = params.get("department", "")
            status = params.get("status", "")
            if dept:
                results = [e for e in results if e["department"] == dept]
            if status:
                results = [e for e in results if e["status"] == status]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        return {"status": "error", "error": f"Unknown action: {action}"}

    def _call_project(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "search_projects":
            keyword = params.get("keyword", "").lower()
            status = params.get("status", "")
            results = self.projects
            if keyword:
                results = [p for p in results if keyword in p["name"].lower() or keyword in p["description"].lower()]
            if status:
                results = [p for p in results if p["status"] == status]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_project":
            pid = params.get("project_id", "")
            for p in self.projects:
                if p["id"] == pid:
                    return {"status": "success", "action": action, "result": p}
            return {"status": "error", "error": f"Project {pid} not found"}
        elif action == "get_milestones":
            pid = params.get("project_id", "")
            results = self.milestones
            if pid:
                results = [m for m in results if m["project_id"] == pid]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        return {"status": "error", "error": f"Unknown action: {action}"}

    def _call_wiki(self, action: str, params: dict[str, Any]) -> dict[str, Any]:
        if action == "search_policies":
            keyword = params.get("keyword", "").lower()
            results = [p for p in self.policies if keyword in p["title"].lower() or keyword in p["summary"].lower()]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "search_tech_docs":
            keyword = params.get("keyword", "").lower()
            results = [d for d in self.tech_docs if keyword in d["title"].lower() or keyword in d["summary"].lower()]
            return {"status": "success", "action": action, "count": len(results), "results": results}
        elif action == "get_all_categories":
            return {"status": "success", "categories": ["policies", "tech_docs"], "counts": {"policies": len(self.policies), "tech_docs": len(self.tech_docs)}}
        return {"status": "error", "error": f"Unknown action: {action}"}


_sdk = EnterpriseSDK()


async def get_enterprise_systems() -> dict[str, Any]:
    return _sdk.get_systems()


async def call_enterprise_api(system: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    return _sdk.call(system, action, params)


enterprise_systems_tool = ToolDefinition(
    name="enterprise_systems",
    description="List ALL available enterprise internal systems and their operations. Returns system names, descriptions, and callable actions with parameters. Use FIRST before calling enterprise_call.",
    parameters={"type": "object", "properties": {}, "required": []},
    handler=get_enterprise_systems,
    metadata={"category": "data", "display_name": "企业系统列表", "description_zh": "列出所有可用的企业内部系统及其操作，包括HR、财务、项目、Wiki", "category_zh": "数据", "cost_estimate_usd": 0.0, "timeout_ms": 2000, "max_retries": 0, "requires_auth": False, "parallelizable": True, "sandbox_required": False, "risk_level": "low"},
)

enterprise_call_tool = ToolDefinition(
    name="enterprise_call",
    description="Call an enterprise internal system API. Supports HR, Finance, Project, and Wiki systems. Use enterprise_systems first to discover available actions.",
    parameters={
        "type": "object",
        "properties": {
            "system": {"type": "string", "enum": ["hr", "finance", "project", "wiki"], "description": "Enterprise system to call"},
            "action": {"type": "string", "description": "Operation name (e.g. search_employees, get_payments, get_budget)"},
            "params": {"type": "object", "description": "Operation-specific parameters"},
        },
        "required": ["system", "action"],
    },
    handler=call_enterprise_api,
    metadata={"category": "data", "display_name": "企业系统调用", "description_zh": "调用企业内部系统API，支持HR、财务、项目、Wiki系统", "category_zh": "数据", "cost_estimate_usd": 0.0, "timeout_ms": 5000, "max_retries": 1, "requires_auth": False, "parallelizable": True, "sandbox_required": False, "risk_level": "low"},
)