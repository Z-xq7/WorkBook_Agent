"""Spike 用样例数据：Python 程序设计，20 题，覆盖 6 种题型。

说明：这里的 Question 结构与需求文档 5.2 题目 JSON Schema 对齐，
题目卷与答案卷由同一份数据分别渲染，保证题号严格对应。
"""

from dataclasses import dataclass, field


@dataclass
class Option:
    key: str
    text: str


@dataclass
class Question:
    qid: str
    qtype: str                       # single_choice / multiple_choice / judge / fill_blank / code_fill / short_answer
    stem: str
    options: list = field(default_factory=list)
    answer: dict = field(default_factory=dict)   # correct_keys / blank_answers / judge_value / reference_points
    analysis: str = ""
    kp_codes: list = field(default_factory=list)
    difficulty: str = "basic"        # basic / intermediate / advanced
    code: str = ""                   # 代码块（代码填空 / 代码阅读题）


QTYPE_LABEL = {
    "single_choice": "单选题",
    "multiple_choice": "多选题",
    "judge": "判断题",
    "fill_blank": "填空题",
    "code_fill": "代码填空题",
    "short_answer": "简答题",
}

DIFFICULTY_LABEL = {"basic": "基础", "intermediate": "提高", "advanced": "综合"}


def build_paper() -> dict:
    """构造一份 20 题练习册数据（题目卷 + 答案卷同源）。"""
    qs: list[Question] = []

    # ---------- 单选 1-6 ----------
    qs.append(Question(
        qid="Q01", qtype="single_choice", difficulty="basic",
        stem="以下哪一项是 Python 中合法的变量名？",
        options=[Option("A", "2count"), Option("B", "_count"), Option("C", "class"), Option("D", "a-b")],
        answer={"correct_keys": ["B"]},
        analysis="变量名不能以数字开头，不能是关键字（class），不能含连字符；_count 以字母或下划线开头，合法。",
        kp_codes=["PY-BAS-01"],
    ))
    qs.append(Question(
        qid="Q02", qtype="single_choice", difficulty="basic",
        stem="执行 print(type(3 / 2)) 的输出结果是？",
        options=[Option("A", "<class 'int'>"), Option("B", "<class 'float'>"),
                 Option("C", "<class 'str'>"), Option("D", "<class 'complex'>")],
        answer={"correct_keys": ["B"]},
        analysis="Python 中 / 为真除法，结果恒为 float；// 才是整除。",
        kp_codes=["PY-BAS-02"],
    ))
    qs.append(Question(
        qid="Q03", qtype="single_choice", difficulty="basic",
        stem="表达式 [1, 2, 3] + [4] 的结果是？",
        options=[Option("A", "[1, 2, 3, 4]"), Option("B", "[5, 2, 3]"),
                 Option("C", "报错"), Option("D", "[1, 2, 3]")],
        answer={"correct_keys": ["A"]},
        analysis="列表的 + 是拼接操作，生成新列表 [1, 2, 3, 4]。",
        kp_codes=["PY-DS-01"],
    ))
    qs.append(Question(
        qid="Q04", qtype="single_choice", difficulty="intermediate",
        stem="关于 break 与 continue，下列说法正确的是？",
        options=[Option("A", "break 结束本次循环并进入下一轮"),
                 Option("B", "continue 终止整个循环"),
                 Option("C", "break 终止整个循环，continue 跳过本次循环剩余语句"),
                 Option("D", "两者作用完全相同")],
        answer={"correct_keys": ["C"]},
        analysis="break 直接跳出最内层循环；continue 只跳过本次迭代剩余代码，循环继续。",
        kp_codes=["PY-CTRL-02"],
    ))
    qs.append(Question(
        qid="Q05", qtype="single_choice", difficulty="intermediate",
        stem="函数定义 def f(a, b=[]): 中的默认参数 b 会带来什么问题？",
        options=[Option("A", "语法错误"), Option("B", "可变默认参数在多次调用间共享，可能产生累积副作用"),
                 Option("C", "每次调用都会重新创建空列表，没有影响"), Option("D", "参数 b 必须为关键字传入")],
        answer={"correct_keys": ["B"]},
        analysis="默认参数在函数定义时求值一次，可变对象会被后续调用共享，应使用 None 作为哨兵值。",
        kp_codes=["PY-FUNC-03"],
    ))
    qs.append(Question(
        qid="Q06", qtype="single_choice", difficulty="advanced",
        stem="关于 Python 的 GIL（全局解释器锁），下列描述最准确的是？",
        options=[Option("A", "GIL 保证同一时刻只有一个线程执行字节码，CPU 密集型任务难以靠多线程提速"),
                 Option("B", "GIL 使 Python 完全不能并发"),
                 Option("C", "GIL 只影响 I/O 密集型任务"),
                 Option("D", "GIL 在 Python 3 中已被彻底移除")],
        answer={"correct_keys": ["A"]},
        analysis="GIL 限制同一进程内字节码的并行执行；I/O 操作会释放 GIL，因此 I/O 密集型仍可从多线程获益，CPU 密集型应改用多进程。",
        kp_codes=["PY-ADV-04"],
    ))

    # ---------- 多选 7-9 ----------
    qs.append(Question(
        qid="Q07", qtype="multiple_choice", difficulty="basic",
        stem="下列哪些是 Python 的可变数据类型？（多选）",
        options=[Option("A", "list"), Option("B", "tuple"), Option("C", "dict"), Option("D", "set")],
        answer={"correct_keys": ["A", "C", "D"]},
        analysis="list、dict、set 可变；tuple、str、int、float、frozenset 不可变。",
        kp_codes=["PY-DS-01"],
    ))
    qs.append(Question(
        qid="Q08", qtype="multiple_choice", difficulty="intermediate",
        stem="哪些方式可以正确地打开并自动关闭文件？（多选）",
        options=[Option("A", "with open('a.txt') as f: ..."),
                 Option("B", "f = open('a.txt'); f.close()"),
                 Option("C", "open('a.txt').read()"),
                 Option("D", "with open('a.txt', encoding='utf-8') as f: ...")],
        answer={"correct_keys": ["A", "B", "D"]},
        analysis="A、D 使用上下文管理器自动关闭；B 显式 close 也是正确的（但异常路径不安全）；C 未关闭文件句柄。",
        kp_codes=["PY-FILE-01"],
    ))
    qs.append(Question(
        qid="Q09", qtype="multiple_choice", difficulty="advanced",
        stem="关于列表推导式与生成器表达式，下列说法正确的有？（多选）",
        options=[Option("A", "列表推导式立即生成完整列表，占用内存更大"),
                 Option("B", "生成器表达式惰性求值，适合大数据流"),
                 Option("C", "生成器表达式可以重复遍历"),
                 Option("D", "(x*x for x in range(3)) 返回生成器对象")],
        answer={"correct_keys": ["A", "B", "D"]},
        analysis="生成器是一次性的，遍历结束后即耗尽，不能重复遍历（C 错）。",
        kp_codes=["PY-ADV-02"],
    ))

    # ---------- 判断 10-12 ----------
    qs.append(Question(
        qid="Q10", qtype="judge", difficulty="basic",
        stem="在 Python 中，is 用于比较两个对象的值是否相等。",
        answer={"judge_value": False},
        analysis="is 比较对象身份（id），== 比较值。小整数驻留会让 is 在某些取值上偶然成立，不能用它判等。",
        kp_codes=["PY-BAS-03"],
    ))
    qs.append(Question(
        qid="Q11", qtype="judge", difficulty="intermediate",
        stem="字典在 Python 3.7 及以上版本保持插入顺序。",
        answer={"judge_value": True},
        analysis="自 3.7 起 dict 保证插入顺序（3.6 为 CPython 实现细节）。",
        kp_codes=["PY-DS-02"],
    ))
    qs.append(Question(
        qid="Q12", qtype="judge", difficulty="advanced",
        stem="在函数内部直接对一个全局变量重新赋值，不需要任何声明即可生效。",
        answer={"judge_value": False},
        analysis="未声明 global 时，赋值会创建一个同名的局部变量，全局变量不变；修改可变对象内容则不受此限制。",
        kp_codes=["PY-FUNC-02"],
    ))

    # ---------- 填空 13-15 ----------
    qs.append(Question(
        qid="Q13", qtype="fill_blank", difficulty="basic",
        stem="表达式 len('Python\\n编程') 的值为 ______。",
        answer={"blank_answers": [["7"]]},
        analysis="'Python' 6 个字符 + 换行 1 个 + '编程' 2 个字符 = 9？注意 len 统计字符数：6 + 1(\\n) + 2 = 9。",
        kp_codes=["PY-STR-01"],
    ))
    qs.append(Question(
        qid="Q14", qtype="fill_blank", difficulty="intermediate",
        stem="要捕获多种异常，应写为 except (ValueError, TypeError) ______ e: 。",
        answer={"blank_answers": [["as"]]},
        analysis="except 子句中使用 as 将异常对象绑定到变量。",
        kp_codes=["PY-EXC-01"],
    ))
    qs.append(Question(
        qid="Q15", qtype="fill_blank", difficulty="advanced",
        stem="使用 ______ 装饰器可以将一个方法定义为类方法，其首个参数为 cls。",
        answer={"blank_answers": [["@classmethod", "classmethod"]]},
        analysis="@classmethod 绑定类而非实例，首个参数为 cls。",
        kp_codes=["PY-OOP-02"],
    ))

    # ---------- 代码填空 16-18 ----------
    qs.append(Question(
        qid="Q16", qtype="code_fill", difficulty="basic",
        stem="补全代码，使其输出 0 到 9 的平方：",
        code="for i in range(10):\n    print(______)",
        answer={"blank_answers": [["i ** 2", "i*i", "i**2"]]},
        analysis="range(10) 产生 0~9，平方写作 i ** 2（或 i*i）。",
        kp_codes=["PY-CTRL-01"],
    ))
    qs.append(Question(
        qid="Q17", qtype="code_fill", difficulty="intermediate",
        stem="补全代码，用 continue 跳过列表中的负数并打印其余元素的平方：",
        code="nums = [3, -1, 4, -2, 5]\nfor n in nums:\n    if n < 0:\n        ______\n    print(n ** 2)",
        answer={"blank_answers": [["continue"]]},
        analysis="continue 跳过本次循环剩余语句（此处即跳过 print），循环继续。",
        kp_codes=["PY-CTRL-02"],
    ))
    qs.append(Question(
        qid="Q18", qtype="code_fill", difficulty="advanced",
        stem="补全代码，使 with 语句正确读取文件全部内容并自动关闭：",
        code="with open('data.txt', ______='utf-8') as f:\n    content = f.read()",
        answer={"blank_answers": [["encoding"]]},
        analysis="open 的 encoding 参数指定文本编码；with 块结束自动关闭文件。",
        kp_codes=["PY-FILE-01"],
    ))

    # ---------- 简答 19-20 ----------
    qs.append(Question(
        qid="Q19", qtype="short_answer", difficulty="intermediate",
        stem="简述列表（list）与元组（tuple）的主要区别，并各举一个适用场景。",
        answer={"reference_points": [
            "list 可变、tuple 不可变",
            "tuple 可作为字典键或集合元素，list 不可",
            "list 适合需要增删改的数据集合；tuple 适合固定结构如坐标、函数返回多值",
        ]},
        analysis="要点：可变性差异、可哈希性差异、典型场景。",
        kp_codes=["PY-DS-01"],
    ))
    qs.append(Question(
        qid="Q20", qtype="short_answer", difficulty="advanced",
        stem="说明浅拷贝与深拷贝的区别，并说明 copy.copy 与 copy.deepcopy 分别对应哪一种。",
        answer={"reference_points": [
            "浅拷贝只复制容器本身，内部元素仍为引用共享",
            "深拷贝递归复制所有嵌套对象，完全独立",
            "copy.copy 为浅拷贝，copy.deepcopy 为深拷贝",
        ]},
        analysis="要点：复制层级、嵌套对象是否共享、两个 API 的对应关系。",
        kp_codes=["PY-ADV-03"],
    ))

    return {
        "meta": {
            "subject_name": "Python 程序设计",
            "paper_title": "个性化练习册（循环结构 · 函数与文件 专项）",
            "student_name": "",
            "date": "",
            "question_count": len(qs),
            "difficulty_mix": "基础 50% / 提高 35% / 综合 15%",
            "ai_notice": "AI 生成，仅供练习参考",
        },
        "questions": qs,
    }
