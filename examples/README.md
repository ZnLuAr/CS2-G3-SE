# 独立运行示例

`statistics_standalone.py` 是器械与体测统计的单文件演示，只使用 Python 标准库，不需要安装数据库或项目运行依赖。

在仓库根目录运行：

```bash
python -B -X utf8 examples/statistics_standalone.py
```

程序使用固定演示数据，输出以下统计：

- 器械总数及可用、维修中、报废数量；
- 各状态占比、位置分组和维修解决率；
- 会员体测记录数、体脂记录数；
- 会员首末次身高、体重和体脂变化。

该文件用于独立演示和课程展示，不连接真实数据库。正式项目统计逻辑位于 `src/services/statistics_service.py`。
