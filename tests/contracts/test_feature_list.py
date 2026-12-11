"""核对功能清单的交付格式契约；只解析 docs/feature-list.csv，不运行业务代码。

在仓库根目录运行：python -B -X utf8 -m unittest discover -s tests/contracts -p "test_*.py" -v
这些检查只能发现编码、列结构、取值白名单、引用完整性、列错位、模块归组
和模块内编号顺序问题，不能判断各功能的「状态」是否与实际交付一致。
"""

from __future__ import annotations

import csv
import io
from pathlib import Path
import re
import unittest


ROOT = Path(__file__).resolve().parents[2]

FEATURE_LIST = ROOT / "docs/feature-list.csv"

# 功能清单表头的 12 列与顺序；清单调整列时同步修改这里和 find_problems 里的检查。
HEADER = [
    "ID", "模块", "功能名称", "功能描述", "优先级", "负责人",
    "状态", "验收要点", "开发备注", "交付类别", "关联ID", "依赖ID",
]

# 状态、优先级和交付类别的取值白名单。状态取值与 docs/README.md 功能清单一节
# 的约定一致：待确认、待开发、开发中、待验收、已完成，遇到阻碍时标阻塞。
# 功能清单新增这三列的取值时，必须同步修改下面三个常量，否则本测试会把新取值当作问题报出来。
STATUSES = ("待开发", "待验收", "开发中", "待确认", "已完成", "阻塞")
PRIORITIES = ("P0", "P1", "P2")
DELIVERY_KINDS = ("工程", "后端业务", "前端", "扩展", "测试")

# 编号形态按现有取值放宽：字母开头，只含字母、数字和连字符，以数字结尾。
# 清单引入其他形态的编号时放宽这条正则。
ID_PATTERN = re.compile(r"[A-Za-z][A-Za-z0-9-]*[0-9]")

# 「关联ID」和「依赖ID」都按英文分号拆分，拆出的编号必须存在于本清单。
REFERENCE_COLUMNS = ("关联ID", "依赖ID")

# 每条记录必填的说明列；「验收要点」另须不等于任何状态取值，用于抓列错位。
REQUIRED_TEXT_COLUMNS = ("功能名称", "功能描述", "验收要点")

VALUE_COLUMNS = (
    ("状态", STATUSES),
    ("优先级", PRIORITIES),
    ("交付类别", DELIVERY_KINDS),
)


def find_problems(data: bytes) -> list[str]:
    """检查功能清单字节并返回问题描述；每条含行号、编号、列名与实际值。"""
    problems: list[str] = []
    if not data.startswith(b"\xef\xbb\xbf"):
        problems.append("文件缺少 UTF-8 BOM")
    if b"\r" in data:
        problems.append("文件包含回车符（CR），应只使用换行（LF）")
    if data and not data.endswith(b"\n"):
        problems.append("文件没有以换行结束")

    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as exc:
        problems.append(f"文件无法按 UTF-8 解码：{exc}")
        return problems

    rows = list(csv.reader(io.StringIO(text)))
    if not rows or not any(rows[0]):
        problems.append("文件缺少表头行")
        return problems

    if rows[0] != HEADER:
        problems.append(f"表头与 12 列定义不一致，实际为：{'、'.join(rows[0])}")

    # 先收集全部编号，供编号查重和引用完整性比对；列数不对的行单独报列数问题。
    id_counts: dict[str, int] = {}
    for row in rows[1:]:
        if len(row) == len(HEADER) and row[0]:
            id_counts[row[0]] = id_counts.get(row[0], 0) + 1
    duplicate_ids = {identifier for identifier, count in id_counts.items() if count > 1}

    for line_number, row in enumerate(rows[1:], start=2):
        label = f"第 {line_number} 行"
        if row and row[0].strip():
            label += f"（ID {row[0]}）"
        if not row:
            problems.append(f"{label}是空行，功能清单不应有空行")
            continue
        if len(row) != len(HEADER):
            problems.append(f"{label}有 {len(row)} 列，应为 {len(HEADER)} 列，可能存在列错位")
            continue
        record = dict(zip(HEADER, row))

        identifier = record["ID"]
        if not identifier.strip():
            problems.append(f"{label}的「ID」为空")
        elif not ID_PATTERN.fullmatch(identifier):
            problems.append(f"{label}的「ID」形态不符合约定（字母开头、以数字结尾）：{identifier}")
        if identifier in duplicate_ids:
            problems.append(f"{label}的「ID」在清单中重复出现：{identifier}")

        for column, allowed in VALUE_COLUMNS:
            value = record[column]
            if value not in allowed:
                problems.append(
                    f"{label}的「{column}」取值不在白名单（{'、'.join(allowed)}）中：{value}"
                )

        for column in REQUIRED_TEXT_COLUMNS:
            if not record[column].strip():
                problems.append(f"{label}的「{column}」不得为空")
        if record["验收要点"] in STATUSES:
            problems.append(
                f"{label}的「验收要点」等于状态取值「{record['验收要点']}」，"
                "可能是在状态列后多插了一格导致后续列整体右移"
            )

        for column in REFERENCE_COLUMNS:
            for token in record[column].split(";"):
                token = token.strip()
                if token and token not in id_counts:
                    problems.append(f"{label}的「{column}」引用了清单中不存在的编号：{token}")

    # 记录按模块归组：同一模块再次出现，说明有记录插进了别的模块的块里。
    # 同一连续块内还检查编号后缀不倒序：后缀取 ID 末尾的十进制数字，只有完整 ID
    # 符合 ID_PATTERN 的行参与比较；列数不对或编号非法的行跳过，避免级联误报。
    seen_modules: set[str] = set()
    current_module: str | None = None
    previous_id: str | None = None
    previous_number: int | None = None
    for line_number, row in enumerate(rows[1:], start=2):
        if len(row) != len(HEADER):
            continue
        module = row[1]
        identifier = row[0]
        suffix: int | None = None
        if ID_PATTERN.fullmatch(identifier):
            suffix = int(re.search(r"[0-9]+$", identifier).group())
        if module == current_module:
            if suffix is None:
                continue
            if previous_number is not None and suffix < previous_number:
                problems.append(
                    f"第 {line_number} 行（ID {identifier}）的编号后缀 {suffix} 小于"
                    f"同模块前一条可比较记录（ID {previous_id}）的编号 {previous_number}，"
                    "同一模块内的编号不得倒序"
                )
            previous_id, previous_number = identifier, suffix
            continue
        if module in seen_modules:
            problems.append(
                f"第 {line_number} 行（ID {row[0]}）的模块「{module}」此前已出现过，"
                "同一模块的记录应连续排列"
            )
        seen_modules.add(module)
        current_module = module
        if suffix is None:
            previous_id, previous_number = None, None
        else:
            previous_id, previous_number = identifier, suffix

    return problems


def build_list_bytes(
    rows: list[list[str]], *, with_bom: bool = True, newline_terminated: bool = True
) -> bytes:
    """把样例行拼成功能清单字节；单元格不用半角逗号和引号，因此无需 CSV 转义。"""
    text = "\n".join(",".join(row) for row in rows)
    if newline_terminated:
        text += "\n"
    payload = text.encode("utf-8")
    return b"\xef\xbb\xbf" + payload if with_bom else payload


def valid_record(identifier: str) -> list[str]:
    """构造一条通过全部检查的 12 列记录，供各用例在其上做单一改动。"""
    return [
        identifier,
        "演示模块",
        "购买次卡",
        "会员购买入场次卡并开通门禁权益",
        "P0",
        "张三",
        "待开发",
        "订单、付款与权益在同一事务中成功或回滚",
        "对应销售服务的售卡方法",
        "后端业务",
        "",
        "",
    ]


class FeatureListContractTests(unittest.TestCase):
    """真实清单必须零问题；构造的坏样本必须报出能定位到行列的问题。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.real_problems = find_problems(FEATURE_LIST.read_bytes())

    def test_real_feature_list_passes_all_checks(self) -> None:
        """仓库中的功能清单当前应满足全部已纳入的检查。"""
        self.assertEqual(self.real_problems, [])

    def test_byte_layer_problems_are_reported(self) -> None:
        """缺 BOM、混入回车符、缺结尾换行各自要报出对应问题。"""
        rows = [HEADER, valid_record("DEMO-01")]
        cases = [
            ("缺 BOM", build_list_bytes(rows, with_bom=False), "文件缺少 UTF-8 BOM"),
            ("回车符", build_list_bytes(rows).replace(b"\n", b"\r\n"), "文件包含回车符（CR），应只使用换行（LF）"),
            ("缺结尾换行", build_list_bytes(rows, newline_terminated=False), "文件没有以换行结束"),
        ]
        for name, data, expected in cases:
            with self.subTest(case=name):
                self.assertEqual(find_problems(data), [expected])

    def test_header_must_match_defined_columns(self) -> None:
        """表头列顺序或列名与定义不一致时报出一条表头问题。"""
        header = HEADER.copy()
        header[1], header[2] = header[2], header[1]
        data = build_list_bytes([header, valid_record("DEMO-01")])
        problems = find_problems(data)
        self.assertEqual(len(problems), 1)
        self.assertIn("表头与 12 列定义不一致", problems[0])

    def test_column_count_change_is_reported(self) -> None:
        """记录多一列或少一列都要报出列数与行号。"""
        eleven = valid_record("DEMO-01")[:11]
        thirteen = valid_record("DEMO-02") + ["多出的一格"]
        for name, row, count in (("少一列", eleven, 11), ("多一列", thirteen, 13)):
            with self.subTest(case=name):
                problems = find_problems(build_list_bytes([HEADER, row]))
                self.assertEqual(len(problems), 1)
                self.assertIn(f"有 {count} 列，应为 12 列", problems[0])

    def test_id_shape_uniqueness_and_presence_are_reported(self) -> None:
        """编号重复、为空、不以数字结尾各自要报出对应问题。"""
        duplicate_rows = [HEADER, valid_record("DEMO-01"), valid_record("DEMO-01")]
        empty_id = valid_record("")
        bad_shape = valid_record("DEMO-A")
        cases = [
            ("重复", build_list_bytes(duplicate_rows), "在清单中重复出现：DEMO-01", 2),
            ("为空", build_list_bytes([HEADER, empty_id]), "的「ID」为空", 1),
            ("形态", build_list_bytes([HEADER, bad_shape]), "形态不符合约定（字母开头、以数字结尾）：DEMO-A", 1),
        ]
        for name, data, expected, count in cases:
            with self.subTest(case=name):
                problems = find_problems(data)
                self.assertEqual(len(problems), count)
                self.assertEqual(sum(expected in problem for problem in problems), count)

    def test_whitelist_violations_are_reported(self) -> None:
        """状态、优先级、交付类别出现白名单以外的取值时逐列报出。"""
        record = valid_record("DEMO-01")
        record[6], record[4], record[9] = "已上线", "P3", "线上交付"
        problems = find_problems(build_list_bytes([HEADER, record]))
        self.assertEqual(len(problems), 3)
        joined = "\n".join(problems)
        self.assertIn("「状态」取值不在白名单", joined)
        self.assertIn("「优先级」取值不在白名单", joined)
        self.assertIn("「交付类别」取值不在白名单", joined)
        self.assertIn("：已上线", joined)
        self.assertIn("：P3", joined)
        self.assertIn("：线上交付", joined)

    def test_every_status_value_passes_whitelist(self) -> None:
        """遍历 STATUSES：每个合法状态单独出现在清单里都不产生问题。"""
        for status in STATUSES:
            with self.subTest(status=status):
                record = valid_record("DEMO-01")
                record[6] = status
                self.assertEqual(find_problems(build_list_bytes([HEADER, record])), [])

    def test_status_whitelist_covers_documented_values(self) -> None:
        """STATUSES 恰为 docs/README.md 约定的状态集合：四种进度外加已完成与阻塞。"""
        self.assertEqual(
            set(STATUSES),
            {"待开发", "待验收", "开发中", "待确认", "已完成", "阻塞"},
        )

    def test_reference_to_unknown_id_is_reported(self) -> None:
        """「关联ID」或「依赖ID」引用清单里不存在的编号时要报出列名与编号。"""
        linked = valid_record("DEMO-01")
        linked[10] = "GHOST-01"
        dependent = valid_record("DEMO-02")
        dependent[11] = "GHOST-02"
        cases = [
            ("关联ID", build_list_bytes([HEADER, linked]), "的「关联ID」引用了清单中不存在的编号：GHOST-01"),
            ("依赖ID", build_list_bytes([HEADER, dependent]), "的「依赖ID」引用了清单中不存在的编号：GHOST-02"),
        ]
        for name, data, expected in cases:
            with self.subTest(case=name):
                problems = find_problems(data)
                self.assertEqual(len(problems), 1)
                self.assertIn(expected, problems[0])

    def test_required_text_columns_are_reported(self) -> None:
        """说明列留空要报出列名；「验收要点」等于状态取值要按列错位报出。"""
        no_name = valid_record("DEMO-01")
        no_name[2] = ""
        no_acceptance = valid_record("DEMO-02")
        no_acceptance[7] = ""
        status_in_acceptance = valid_record("DEMO-03")
        status_in_acceptance[7] = "待验收"
        cases = [
            ("名称为空", build_list_bytes([HEADER, no_name]), "的「功能名称」不得为空"),
            ("要点为空", build_list_bytes([HEADER, no_acceptance]), "的「验收要点」不得为空"),
            ("要点是状态值", build_list_bytes([HEADER, status_in_acceptance]), "等于状态取值「待验收」"),
        ]
        for name, data, expected in cases:
            with self.subTest(case=name):
                problems = find_problems(data)
                self.assertEqual(len(problems), 1)
                self.assertIn(expected, problems[0])

    def test_incident_column_shift_is_reported(self) -> None:
        """状态列后多插一格、后续列右移且仍为 12 列的八行，取值与列错位问题都要报出。"""
        rows = [HEADER]
        for number in range(1, 9):
            original = valid_record(f"DEMO-{number:02d}")
            rows.append(original[:7] + ["待验收", *original[7:11]])
        problems = find_problems(build_list_bytes(rows))
        joined = "\n".join(problems)
        self.assertEqual(joined.count("「交付类别」取值不在白名单"), 8)
        self.assertEqual(joined.count("「验收要点」等于状态取值"), 8)
        self.assertIn("（ID DEMO-05）", joined)

    def test_module_grouping_must_be_contiguous(self) -> None:
        """同一模块的记录被另一模块隔开时，报出再次出现的那一行的行号与模块名。"""
        first = valid_record("DEMO-01")
        first[1] = "会员"
        other = valid_record("DEMO-02")
        other[1] = "预约"
        second = valid_record("DEMO-03")
        second[1] = "会员"
        third = valid_record("DEMO-04")
        third[1] = "会员"
        problems = find_problems(build_list_bytes([HEADER, first, other, second, third]))
        self.assertEqual(problems, ["第 4 行（ID DEMO-03）的模块「会员」此前已出现过，同一模块的记录应连续排列"])

    def test_module_suffix_descending_is_reported(self) -> None:
        """同一模块块内编号后缀倒序时，报出行号、ID 与前后两条记录的编号。"""
        rows = [HEADER]
        for number in (1, 3, 2):
            record = valid_record(f"SYS-{number:02d}")
            record[1] = "基础"
            rows.append(record)
        problems = find_problems(build_list_bytes(rows))
        self.assertEqual(
            problems,
            ["第 4 行（ID SYS-02）的编号后缀 2 小于同模块前一条可比较记录（ID SYS-03）的编号 3，"
             "同一模块内的编号不得倒序"],
        )

    def test_module_suffix_equal_numbers_and_module_restart_are_allowed(self) -> None:
        """同号不同前缀先后排列、新模块重新从小编号开始，都不算倒序。"""
        same_number = []
        for identifier in ("SYS-01", "SYS-02", "UI-02", "UI-03"):
            record = valid_record(identifier)
            record[1] = "基础"
            same_number.append(record)
        restart = []
        for identifier, module in (
            ("MEM-05", "会员"), ("MEM-06", "会员"), ("BOOK-01", "预约"), ("BOOK-02", "预约"),
        ):
            record = valid_record(identifier)
            record[1] = module
            restart.append(record)
        for name, rows in (("同号不同前缀", same_number), ("跨模块重开小编号", restart)):
            with self.subTest(case=name):
                self.assertEqual(find_problems(build_list_bytes([HEADER, *rows])), [])

    def test_module_suffix_check_skips_incomparable_rows(self) -> None:
        """编号形态非法或列数不对的行不参与顺序比较，也不产生级联问题。

        参与比较以完整 ID 形态判定，不以数字结尾判定：DEMO_09 以数字结尾但含
        下划线，仍不参与比较。列数不对的行在模块遍历中整个跳过，不更新模块与
        基准状态：短行编号取大数后缀，参与比较会误报倒序；模块格错位的宽行若
        参与，会把后续合法行误报成模块不连续。最后两组守护比较基准的维护：新
        模块首行编号形态非法时不沿用上一模块的基准；同模块内跳过非法行时不清
        空基准（否则非法行之后的真实倒序会漏报）。
        """
        comparable = []
        for identifier in ("SYS-01", "SYS-02"):
            record = valid_record(identifier)
            record[1] = "基础"
            comparable.append(record)
        bad_shape = valid_record("DEMO-A")
        bad_shape[1] = "基础"
        short_row = valid_record("DEMO-09")[:11]
        short_row[1] = "基础"

        def in_module(identifier: str, module: str) -> list[str]:
            record = valid_record(identifier)
            record[1] = module
            return record

        cases = [
            ("编号形态非法", [HEADER, comparable[0], bad_shape, comparable[1]], 1,
             ["形态不符合约定"]),
            ("编号形态非法但以数字结尾", [HEADER, comparable[0], in_module("DEMO_09", "基础"),
             comparable[1]], 1,
             ["形态不符合约定"]),
            ("列数不对", [HEADER, comparable[0], short_row, comparable[1]], 1,
             ["应为 12 列"]),
            ("列数不对且模块格错位", [HEADER, comparable[0],
             ["X-07", "错位模块", *valid_record("X-07")[2:12], "多出的一格"], comparable[1]], 1,
             ["应为 12 列"]),
            ("新模块首行编号形态非法", [HEADER, in_module("MEM-05", "会员"),
             in_module("DEMO-A", "预约"), in_module("BOOK-01", "预约")], 1,
             ["形态不符合约定"]),
            ("同模块内非法行之后的倒序仍报出", [HEADER, in_module("SYS-03", "基础"),
             in_module("DEMO-A", "基础"), in_module("SYS-02", "基础")], 2,
             ["形态不符合约定",
              "编号后缀 2 小于同模块前一条可比较记录（ID SYS-03）的编号 3"]),
        ]
        for name, rows, expected_count, fragments in cases:
            with self.subTest(case=name):
                problems = find_problems(build_list_bytes(rows))
                self.assertEqual(len(problems), expected_count)
                for fragment in fragments:
                    self.assertEqual(sum(fragment in problem for problem in problems), 1)


if __name__ == "__main__":
    unittest.main()
