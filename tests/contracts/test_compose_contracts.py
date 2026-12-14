"""核对容器编排（compose.yml）的部署合同；只需标准库，不启动 Docker。

在仓库根目录运行：python -B -X utf8 -m unittest discover -s tests/contracts -p test_compose_contracts.py -v
这些检查只能发现编排漂移，不能证明容器在真实环境中构建、启动或联机成功。
"""

from __future__ import annotations

from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[2]
COMPOSE = ROOT / "compose.yml"


def _parse_scalar(text: str) -> str:
    """读取标量值；成对的引号只作为 YAML 语法剥掉，不解释内部字符。"""
    stripped = text.strip()
    if len(stripped) >= 2 and stripped[0] == stripped[-1] and stripped[0] in "\"'":
        return stripped[1:-1]
    return stripped


def parse_compose(path: Path) -> dict:
    """解析 compose.yml 用到的受限 YAML 子集，返回普通 dict 与 list。

    只支持映射嵌套、标量值和「- 前缀」的标量序列，注释行与空行跳过；
    遇到其他写法抛 ValueError，让编排格式漂移在收集阶段显式失败。
    """
    entries: list[tuple[int, str]] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        entries.append((len(raw) - len(raw.lstrip(" ")), raw.strip()))

    position = 0

    def parse_block(indent: int) -> object:
        nonlocal position
        if entries[position][1].startswith("- "):
            items: list[str] = []
            while position < len(entries) and entries[position][0] == indent:
                content = entries[position][1]
                if not content.startswith("- "):
                    break
                items.append(_parse_scalar(content[2:]))
                position += 1
            return items
        mapping: dict[str, object] = {}
        while position < len(entries) and entries[position][0] == indent:
            content = entries[position][1]
            key, separator, rest = content.partition(":")
            if not separator or not key.strip():
                raise ValueError(f"compose.yml 中无法解析的行：{content}")
            key = key.strip()
            position += 1
            rest = rest.strip()
            if rest:
                mapping[key] = _parse_scalar(rest)
            elif position < len(entries) and entries[position][0] > indent:
                mapping[key] = parse_block(entries[position][0])
            else:
                mapping[key] = None
        return mapping

    return parse_block(entries[0][0])  # type: ignore[return-value]


def parse_seconds(value: object) -> int:
    """把 compose 的时长标量换算成秒；当前编排只使用「数字s」写法。"""
    text = str(value).strip()
    if text.endswith("s"):
        text = text[:-1]
    return int(text)


class ComposeContractTests(unittest.TestCase):
    """固定部署合同的静态面：服务名、容器名、端口发布与冷启动健康窗口。"""

    @classmethod
    def setUpClass(cls) -> None:
        cls.compose = parse_compose(COMPOSE)
        cls.services = cls.compose["services"]

    def test_project_name_is_gym(self) -> None:
        """项目名 gym 是默认容器名（gym-db-1 这类）的前缀来源，不随部署漂移。"""
        self.assertEqual(self.compose["name"], "gym")

    def test_services_are_exactly_db_api_web(self) -> None:
        """服务名是服务发现（config.json 的 db、Caddyfile 的 api:8000）的依据。"""
        self.assertEqual(set(self.services), {"db", "api", "web"})

    def test_each_service_has_fixed_single_instance_container_name(self) -> None:
        """部署合同为单实例：三个容器名固定，取代 Compose 默认的带序号名称。"""
        self.assertEqual(
            {name: self.services[name].get("container_name") for name in ("db", "api", "web")},
            {"db": "gym-db", "api": "gym-api", "web": "gym-web"},
        )

    def test_only_web_publishes_ports_and_defaults_to_loopback(self) -> None:
        """db 与 api 不向宿主机发布端口；web 默认只发布回环 30022。"""
        self.assertNotIn("ports", self.services["db"])
        self.assertNotIn("ports", self.services["api"])
        self.assertEqual(
            self.services["web"]["ports"],
            ["${SITE_BIND:-127.0.0.1}:${SITE_PORT:-30022}:8080"],
        )

    def test_db_healthcheck_probes_tcp_port(self) -> None:
        """探测走 TCP，避免被初始化阶段只监听 Unix socket 的临时实例骗过。"""
        test = self.services["db"]["healthcheck"]["test"]
        self.assertIn("mysqladmin", test)
        self.assertIn("--protocol=tcp", test)

    def test_db_healthcheck_window_covers_first_time_initialization(self) -> None:
        """冷启动窗口不短于 300 秒，且保留现有的探测节奏与失败次数上限。"""
        healthcheck = self.services["db"]["healthcheck"]
        self.assertEqual(healthcheck["interval"], "5s")
        self.assertEqual(healthcheck["timeout"], "5s")
        self.assertEqual(healthcheck["retries"], "20")
        self.assertGreaterEqual(parse_seconds(healthcheck["start_period"]), 300)

    def test_api_and_web_wait_for_dependencies(self) -> None:
        """api 等数据库健康才启动，web 等 api 启动；不放宽依赖条件。"""
        self.assertEqual(
            self.services["api"]["depends_on"],
            {"db": {"condition": "service_healthy"}},
        )
        self.assertEqual(self.services["web"]["depends_on"], ["api"])

    def test_named_volumes_are_db_data_and_backend_logs(self) -> None:
        """数据卷仍是 db-data 与 backend-logs，容器名调整不移动数据落点。"""
        self.assertEqual(set(self.compose["volumes"]), {"db-data", "backend-logs"})


if __name__ == "__main__":
    unittest.main()
