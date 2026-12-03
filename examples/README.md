# 器械与体测统计示例

`statistics_demo.py` 使用项目公共 View 和正式统计服务，演示固定器械、维修与体测数据的汇总结果。

在仓库根目录安装依赖后运行：

```bash
python -m pip install -r requirements/all.txt -r requirements/dev.txt
python -B -X utf8 -m examples.statistics_demo
```

程序调用：

- `src/models/contracts.py` 中的器械、维修和体测 View；
- `src/models/statistics.py` 中的统计结果类型；
- `src/services/statistics_service.py` 中的 `summarize_equipment` 和 `summarize_measurements`。

输出包括器械数量与状态占比、位置分组、维修解决率，以及会员体测记录数和首末次身高、体重、体脂变化。示例使用固定数据，不连接真实数据库。
