"""任务 DAG 数据结构 —— TaskNode、TaskGraph、TaskResult。
该文件在多智能体架构中的角色：
  定义任务有向无环图（DAG）的核心数据结构。TaskGraph 是 SupervisorAgent（规划者）
  生成的任务计划，由 TaskGraphEngine（执行引擎）进行拓扑排序后逐层并行执行。

TaskGraph 是一个有向无环图，其中：
- 节点（Nodes）= 任务（如：研究 X、计算 Y 等）
- 边（Edges）= 依赖关系（任务 B 需要任务 A 的输出结果）
- 层级（Levels）= 可以并行执行的拓扑层
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any


class TaskStatus(str, Enum):
    """任务状态枚举 —— 描述任务在 DAG 执行流程中所处的生命周期阶段。

    状态流转示意：
    PENDING → RUNNING → COMPLETED（成功路径）
    PENDING → RUNNING → FAILED（失败路径）
    PENDING → RUNNING → RETRYING → RUNNING → ...（重试路径）
    """
    PENDING = "pending"       # 等待执行：任务尚未开始，等待依赖任务完成
    RUNNING = "running"       # 正在执行：任务已分配给 Specialist 正在运行
    COMPLETED = "completed"   # 已完成：任务成功执行完毕
    FAILED = "failed"         # 执行失败：任务经过所有重试后仍然失败
    RETRYING = "retrying"     # 正在重试：任务失败后正在重新尝试
    SKIPPED = "skipped"       # 已跳过：因依赖失败等原因被跳过不执行


class TaskPriority(int):
    """任务优先级，从 1（最高）到 5（最低）。

    优先级用于在同层级内决定任务的调度顺序，数值越小优先级越高。
    """
    pass


@dataclass
class TaskNode:
    """DAG 中的单个任务节点。

    每个 TaskNode 代表一个可由 Specialist 执行的子任务。
    通过 dependencies 字段定义任务间的依赖关系，形成有向无环图。

    属性：
        id:               任务唯一标识符（如 "t1"、"research_competitors"）
        description:      任务的自然语言描述，供 Specialist 理解任务目标
        assigned_agent:   指定由哪个 Specialist 执行此任务（"research" | "data" | "browser"）
        dependencies:     依赖的任务 ID 列表 —— 这些任务必须在此任务之前完成
        priority:         执行优先级（1 = 最高优先级，先调度）
        expected_output:  期望输出的格式或内容描述（帮助 Specialist 聚焦输出方向）
        input_context:    从依赖任务结果中注入的上下文（由执行引擎自动填充）
        max_retries:      最大重试次数，超过后触发故障恢复升级
        timeout_seconds:  单个任务执行超时时间（秒）
        metadata:         任意元数据字典，用于存储任务相关的额外信息
    """

    id: str
    description: str
    assigned_agent: str
    dependencies: list[str] = field(default_factory=list)  # 空列表 = 无依赖，可立即执行
    priority: int = 1  # 默认最高优先级
    expected_output: str = ""
    input_context: str = ""  # 由引擎在执行前根据依赖结果自动填充
    max_retries: int = 2  # 默认最多重试 2 次
    timeout_seconds: int = 60  # 默认 60 秒超时
    metadata: dict[str, Any] = field(default_factory=dict)

    def __hash__(self) -> int:
        """基于任务 ID 的哈希值，使 TaskNode 可用于集合和字典键。"""
        return hash(self.id)


@dataclass
class TaskResult:
    """单个 TaskNode 的执行结果。

    包含任务执行后的完整信息，用于：
    1. 注入到下游依赖任务的 input_context 中
    2. SupervisorAgent 综合所有结果生成最终回答
    3. 故障恢复决策分析

    属性：
        task_id:     对应的任务 ID
        status:      最终任务状态（COMPLETED 或 FAILED）
        output:      任务执行成功的输出内容（自然语言文本）
        error:       任务失败时的错误信息
        duration_ms: 任务执行耗时（毫秒）
        iterations:  ReAct 循环的迭代次数
        tool_calls:  记录所有工具调用详情（工具名、参数、返回结果摘要）
        metadata:    额外元数据
    """

    task_id: str
    status: TaskStatus
    output: str = ""
    error: str = ""
    duration_ms: float = 0.0
    iterations: int = 0
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # 记录工具调用历史
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def is_success(self) -> bool:
        """判断任务是否成功完成。"""
        return self.status == TaskStatus.COMPLETED

    @property
    def is_failed(self) -> bool:
        """判断任务是否最终失败。"""
        return self.status == TaskStatus.FAILED


@dataclass
class TaskGraph:
    """任务的 DAG 有向无环图 —— 多智能体执行的核心数据结构。

    在整个多智能体架构中，TaskGraph 扮演着"执行计划"的角色：
    - SupervisorAgent（监督者）根据用户目标生成 TaskGraph
    - TaskGraphEngine（执行引擎）对其进行拓扑分层并并行执行
    - 执行完成后 SupervisorAgent 综合所有 TaskResult 生成最终答案

    属性：
        goal:      用户的最终目标（自然语言描述）
        tasks:     图中所有的任务节点列表
        max_depth: 允许的最大 DAG 深度（用于验证，防止规划过于复杂）
        metadata:  额外元数据（如 LLM 原始规划 JSON）
    """

    goal: str
    tasks: list[TaskNode] = field(default_factory=list)
    max_depth: int = 3  # 默认最大深度为 3 层
    metadata: dict[str, Any] = field(default_factory=dict)

    def get_task(self, task_id: str) -> TaskNode | None:
        """根据任务 ID 查找任务节点。

        参数：
            task_id: 要查找的任务 ID

        返回：
            找到的 TaskNode 或 None（如果不存在）
        """
        for task in self.tasks:
            if task.id == task_id:
                return task
        return None

    def get_dependents(self, task_id: str) -> list[TaskNode]:
        """获取依赖于指定任务的所有下游任务。

        参数：
            task_id: 被依赖的任务 ID

        返回：
            所有将 task_id 列为自己依赖的任务节点列表
        """
        return [t for t in self.tasks if task_id in t.dependencies]

    def get_roots(self) -> list[TaskNode]:
        """获取所有根任务（无依赖项，是 DAG 执行的起点）。

        根任务没有前置依赖，可以在执行的第一层立即并行启动。

        返回：
            无依赖项的任务节点列表
        """
        return [t for t in self.tasks if not t.dependencies]

    def get_leaves(self) -> list[TaskNode]:
        """获取所有叶子任务（没有被其他任务依赖，是 DAG 执行的终点）。

        叶子任务的结果不会影响其他任务，通常包含最终分析或汇总任务。

        返回：
            未被其他任务依赖的任务节点列表
        """
        # 收集所有被其他任务依赖的任务 ID
        all_deps = set()
        for t in self.tasks:
            all_deps.update(t.dependencies)
        # 不在依赖集合中的任务即为叶子节点
        return [t for t in self.tasks if t.id not in all_deps]

    def validate(self) -> list[str]:
        """验证 DAG 图的完整性和正确性。

        检查项：
        1. 是否有重复的任务 ID
        2. 依赖引用的任务是否存在
        3. 是否存在环路（使用 DFS 三色标记法检测）
        4. DAG 深度是否超过 max_depth 限制

        返回：
            问题描述列表，空列表表示验证通过
        """
        problems = []  # 问题收集列表
        task_ids = {t.id for t in self.tasks}  # 所有任务 ID 的集合

        # 检查 1：重复 ID 检测 —— 如果集合大小小于列表长度说明有重复
        if len(task_ids) != len(self.tasks):
            problems.append("Duplicate task IDs found")

        # 检查 2：依赖引用存在性 —— 确保每个依赖都在任务集合中
        for task in self.tasks:
            for dep_id in task.dependencies:
                if dep_id not in task_ids:
                    problems.append(f"Task '{task.id}' depends on unknown task '{dep_id}'")

        # 检查 3：环路检测 —— 使用 DFS 三色标记法
        if self._has_cycle():
            problems.append("Cycle detected in task graph")

        # 检查 4：深度检查 —— 如果有环路则跳过，避免无限递归
        if not problems:
            depth = self._compute_depth()
            if depth > self.max_depth:
                problems.append(f"Graph depth {depth} exceeds max {self.max_depth}")

        return problems

    def is_valid(self) -> bool:
        """判断 DAG 图是否有效（无环路、无缺失依赖等）。

        返回：
            True 如果验证通过，False 如果存在任何问题
        """
        return len(self.validate()) == 0

    def _has_cycle(self) -> bool:
        """使用 DFS 三色标记法检测 DAG 中是否存在环路。

        算法说明（三色标记法）：
        - WHITE（白色，0）：节点尚未被访问
        - GRAY（灰色，1）：节点正在被访问（在当前 DFS 递归栈中）
        - BLACK（黑色，2）：节点及其所有后继节点已处理完毕

        如果在 DFS 过程中遇到 GRAY 节点，说明存在后向边（back edge），即检测到环路。

        返回：
            True 如果存在环路，False 如果图是无环的
        """
        # --- 三色标记常量 ---
        WHITE, GRAY, BLACK = 0, 1, 2  # 白色=未访问, 灰色=访问中, 黑色=已完成
        # 初始化：所有节点标记为白色（未访问）
        color = {t.id: WHITE for t in self.tasks}

        def dfs(node_id: str) -> bool:
            """对单个节点执行 DFS，检测从该节点出发是否存在环路。

            返回 True 表示检测到环路。
            """
            color[node_id] = GRAY  # 标记为访问中（入栈）
            task = self.get_task(node_id)
            if task:
                for dep_id in task.dependencies:
                    # 如果依赖节点不在图中，跳过（将在 validate 中被捕获）
                    if dep_id not in color:
                        continue
                    # 关键检测：如果依赖节点是 GRAY，说明当前正在访问它 → 存在环路
                    if color[dep_id] == GRAY:
                        return True  # 检测到后向边，有环
                    # 如果依赖节点是 WHITE 且其 DFS 检测到环
                    if color[dep_id] == WHITE and dfs(dep_id):
                        return True
            color[node_id] = BLACK  # 标记为处理完成（出栈）
            return False

        # 遍历所有未访问的节点，确保覆盖整个图（处理非连通图的情况）
        for task in self.tasks:
            if color[task.id] == WHITE and dfs(task.id):
                return True
        return False

    def _compute_depth(self) -> int:
        """使用拓扑最长路径算法计算 DAG 的最大深度。

        深度定义：从任意根节点到叶节点的最长路径长度。
        例如：根节点深度为 0，其直接子节点深度为 1，以此类推。

        内部使用记忆化（缓存 depths 字典）避免重复计算，
        使用 visiting 集合防止环路导致的无限递归。

        返回：
            DAG 的最大深度值
        """
        depths: dict[str, int] = {}  # 记忆化缓存：节点 ID → 深度
        visiting: set[str] = set()  # 防环路守卫：正在访问中的节点集合

        def get_depth(node_id: str) -> int:
            """递归计算单个节点的深度（从该节点到最深叶节点的路径长度）。"""
            if node_id in depths:
                return depths[node_id]  # 已计算过，直接返回缓存值
            if node_id in visiting:
                return 0  # 检测到环路，返回 0 中断递归
            visiting.add(node_id)

            task = self.get_task(node_id)
            if not task or not task.dependencies:
                depths[node_id] = 0  # 无依赖 → 深度为 0（根节点层）
            else:
                # 只考虑图中实际存在的依赖节点
                valid_deps = [d for d in task.dependencies if self.get_task(d)]
                if valid_deps:
                    # 深度 = 1 + 所有有效依赖中最深的那个
                    depths[node_id] = 1 + max(get_depth(d) for d in valid_deps)
                else:
                    depths[node_id] = 0  # 依赖都不在图中，视为根节点
            return depths[node_id]

        # 计算所有节点的深度（get_depth 有记忆化，重复调用开销低）
        for task in self.tasks:
            get_depth(task.id)

        # 返回最大深度值，空图返回 0
        return max(depths.values()) if depths else 0