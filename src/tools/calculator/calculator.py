"""计算器工具模块 - 在安全沙箱环境中执行数学表达式求值。

安全性设计：
    本模块采用多层安全防护策略防止代码注入：
    1. 白名单机制：只允许预定义的安全函数和常量
    2. 危险模式检测：对输入表达式进行正则扫描，拒绝危险构造
    3. 编译期检查：通过 Python 的 compile() 验证语法，并检查代码中引用的所有名称
    4. 受限执行环境：使用自定义的 safe_globals 和 __builtins__，隔离执行上下文

    不依赖任何外部网络或 API，纯本地计算，零费用。
"""

import math  # Python 标准数学库，提供三角函数、对数、常量等
import operator  # Python 运算符模块，提供 +、-、*、/ 等操作符的函数形式
import re  # 正则表达式，用于危险模式检测

from src.tools.base import ToolDefinition  # 工具定义基类


# ============================================================================
# 安全白名单 — 只允许这些函数和常量在表达式中使用
# 不允许导入语句、属性访问、赋值等危险操作
# ============================================================================
ALLOWED_NAMES = {
    # 数学函数：安全执行环境中的数学运算函数
    "abs": abs,            # 绝对值
    "round": round,        # 四舍五入
    "min": min,            # 最小值
    "max": max,            # 最大值
    "sum": sum,            # 求和
    "pow": pow,            # 幂运算
    "sqrt": math.sqrt,     # 平方根
    "log": math.log,       # 自然对数（也可指定底数）
    "log10": math.log10,   # 以 10 为底的对数
    "log2": math.log2,     # 以 2 为底的对数
    "exp": math.exp,       # e 的 x 次方
    # 三角函数：角度需使用弧度制
    "sin": math.sin,       # 正弦
    "cos": math.cos,       # 余弦
    "tan": math.tan,       # 正切
    "asin": math.asin,     # 反正弦
    "acos": math.acos,     # 反余弦
    "atan": math.atan,     # 反正切
    # 角度工具
    "degrees": math.degrees,  # 弧度转角度
    "radians": math.radians,  # 角度转弧度
    # 取整函数
    "ceil": math.ceil,        # 向上取整
    "floor": math.floor,      # 向下取整
    "trunc": math.trunc,      # 截断小数部分
    # 数论函数
    "factorial": math.factorial,  # 阶乘
    "gcd": math.gcd,              # 最大公约数
    # 数学常量
    "pi": math.pi,      # 圆周率 PI
    "e": math.e,        # 自然常数 e
    "tau": math.tau,    # tau = 2*PI
    # 运算符（映射为函数形式，用于 eval 安全性）
    "+": operator.add,       # 加法运算符
    "-": operator.sub,       # 减法运算符
    "*": operator.mul,       # 乘法运算符
    "/": operator.truediv,   # 真除法（总是返回浮点数）
    "//": operator.floordiv, # 整数除法（向下取整）
    "%": operator.mod,       # 取模运算符
    "**": operator.pow,      # 幂运算符
}

# ============================================================================
# 危险模式检测 — 拒绝包含以下模式之一的所有表达式
# 这些模式可能被用于代码注入或绕过安全限制
# ============================================================================
DANGEROUS_PATTERNS = [
    r"__",           # 双下划线（dunder）属性，可能访问 __class__, __bases__ 等内部属性
    r"import\b",     # import 语句，可能导入危险模块
    r"exec\b",       # exec() 函数，执行任意 Python 代码
    r"eval\b",       # eval() 函数，嵌套执行任意表达式
    r"open\b",       # open() 函数，文件系统访问
    r"compile\b",    # compile() 函数，编译任意代码
    r"globals\b",    # globals() 函数，访问全局命名空间
    r"locals\b",     # locals() 函数，访问局部命名空间
    r"getattr\b",    # getattr() 函数，动态属性访问
    r"setattr\b",    # setattr() 函数，动态属性设置
    r"delattr\b",    # delattr() 函数，动态属性删除
    r"class\b",      # class 关键字，类定义
    r"lambda\b",     # lambda 关键字，匿名函数
    r"def\b",        # def 关键字，函数定义
    r"yield\b",      # yield 关键字，生成器
    r"raise\b",      # raise 关键字，抛出异常
    r"assert\b",     # assert 关键字，断言
    r"break\b",      # break 关键字，流程控制
    r"continue\b",   # continue 关键字，流程控制
    r"return\b",     # return 关键字，返回值
    r"pass\b",       # pass 关键字
    r"global\b",     # global 关键字，全局变量声明
    r"nonlocal\b",   # nonlocal 关键字，非局部变量声明
    r"with\b",       # with 关键字，上下文管理器（可能用于文件操作）
    r"as\b",         # as 关键字，别名（配合 import 使用）
]

# ============================================================================
# 安全内置函数白名单 — 只允许这些 Python 内置函数
# ============================================================================
SAFE_BUILTINS = {
    "abs": abs,         # 绝对值
    "round": round,     # 四舍五入
    "min": min,         # 最小值
    "max": max,         # 最大值
    "sum": sum,         # 求和
    "len": len,         # 长度
    "range": range,     # 范围（生成数列）
    "int": int,         # 整数转换
    "float": float,     # 浮点数转换
    "str": str,         # 字符串转换
    "bool": bool,       # 布尔转换
    "list": list,       # 列表转换
    "tuple": tuple,     # 元组转换
    "dict": dict,       # 字典转换
    "True": True,       # 布尔真值
    "False": False,     # 布尔假值
    "None": None,       # None 值
}


async def evaluate(expression: str) -> dict:
    """在沙箱环境中安全执行数学表达式求值。

    安全性保障机制（多层防御）：
    1. 正则扫描：检查表达式是否包含任何危险模式（import、eval、exec 等）
    2. compile 语法检查：先编译代码树，验证语法正确性
    3. 名称白名单检查：遍历编译后的代码树，确保所有引用的名称都在白名单中
    4. 受限执行：使用自定义的 safe_globals 和 __builtins__ 执行

    参数：
        expression: 数学表达式字符串（例如 "sqrt(144) + 2**10"）

    返回：
        {
            "result": 数值或 None（计算结果）,
            "expression": 字符串（原始表达式）,
            "error": 字符串或 None（错误信息）,
            "steps": 字符串列表（执行步骤说明）
        }
    """
    original = expression.strip()  # 去除首尾空白

    # ---- 第一层防护：正则扫描检测危险模式 ----
    normalized = original.lower()  # 转为小写，确保大小写不敏感的匹配
    for pattern in DANGEROUS_PATTERNS:
        if re.search(pattern, normalized):
            # 发现危险模式，立即拒绝，不进行任何代码执行
            return {
                "result": None,
                "expression": original,
                # strip('\\b') 只是为了在错误信息中去除 \b 边界标记，使显示更清晰
                "error": f"Expression contains forbidden construct: '{pattern.strip('\\b')}'",
                "steps": ["Security check failed."],
            }

    # ---- 构建安全的执行环境 ----
    # safe_globals 包含允许的函数和常量
    # SAFE_BUILTINS 作为 __builtins__ 替代默认的内置函数集合
    safe_globals = {"__builtins__": SAFE_BUILTINS, **ALLOWED_NAMES}
    safe_locals: dict = {}  # 空的局部变量空间，不允许在表达式中创建变量

    try:
        # ---- 第二层防护：编译代码，检查语法 ----
        # compile 的第三个参数 "eval" 模式只允许表达式，不允许语句
        code = compile(original, "<calculator>", "eval")

        # ---- 第三层防护：名称白名单检查 ----
        # code.co_names 包含代码对象中引用的所有变量/函数名
        for name in code.co_names:
            # 如果引用的名称既不在 safe_globals 中也不在 SAFE_BUILTINS 中，拒绝执行
            if name not in safe_globals and name not in SAFE_BUILTINS:
                return {
                    "result": None,
                    "expression": original,
                    "error": f"'{name}' is not an allowed function or constant.",
                    "steps": [f"Name '{name}' is blocked for safety."],
                }

        # ---- 执行表达式 ----
        # 使用受限的全局和局部命名空间执行编译后的代码
        result = eval(code, safe_globals, safe_locals)

        # 成功返回
        return {
            "result": result,
            "expression": original,
            "steps": [f"Evaluated: {original} = {result}"],
        }
    except SyntaxError as e:
        # 语法错误分支：表达式格式不正确（如括号不匹配、运算符错误）
        return {
            "result": None,
            "expression": original,
            "error": f"Syntax error: {e.msg}",
            "steps": [f"Could not parse expression: {e.msg}"],
        }
    except ZeroDivisionError:
        # 除零错误分支：表达式中出现除以零的情况
        return {
            "result": None,
            "expression": original,
            "error": "Division by zero.",
            "steps": ["Error: division by zero."],
        }
    except Exception as e:
        # 其他未知错误分支：兜底捕获所有未预期的异常
        return {
            "result": None,
            "expression": original,
            "error": str(e),
            "steps": [f"Error evaluating expression: {e}"],
        }


# ============================================================================
# 工具定义实例 — 向 ToolRegistry 注册此工具的入口
# ============================================================================
calculator_tool = ToolDefinition(
    name="calculator",
    description="Evaluate mathematical expressions. Supports arithmetic, trigonometry, logarithms, exponents, and constants (pi, e). Use for calculations that require precision.",
    parameters={
        "type": "object",
        "properties": {
            "expression": {
                "type": "string",
                "description": "The mathematical expression to evaluate. Examples: 'sqrt(144) + 2**10', 'sin(pi/2)', 'log(100, 10)'",
            },
        },
        "required": ["expression"],  # expression 是必选参数
    },
    handler=evaluate,  # 绑定异步处理器函数
    metadata={
        "category": "compute",          # 工具分类：计算类
        "display_name": "数学计算器",
        "description_zh": "执行数学表达式运算，支持算术、三角函数、对数、指数和常量(pi, e)",
        "category_zh": "计算",
        "cost_estimate_usd": 0.0,       # 零费用：纯本地计算，无 API 调用
        "timeout_ms": 5000,             # 超时 5 秒：复杂计算可能耗时，但通常很快
        "max_retries": 0,               # 不重试：纯函数，重试无意义
        "requires_auth": False,         # 无需认证
        "parallelizable": True,         # 可并行执行（无状态、无副作用）
        "sandbox_required": False,      # 本身已经是沙箱执行
        "risk_level": "low",            # 低风险：有安全措施，不会影响系统
    },
)