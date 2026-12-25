# Tongji_IoT_Final_Projcet

> **《2026_2027_1 物联网应用概论》期末项目**：某区域温度/湿度/气压数据发布订阅及分析处理系统  
> 基于 **OASIS MQTT 3.1.1（Eclipse Mosquitto 2.1.4）+ FastAPI + SQLite + 离线 ECharts + Scikit-Learn** 构建的四端协同物联网监控与预测分析平台。

---

## 一、快速启动（启动入口位于根目录）

### 方式 1：源码运行（推荐，已内置便携版 Mosquitto 2.1.4）
1. 安装 Python 3.10+ 依赖：
   ```bash
   pip install -r requirements.txt
   ```
2. 直接双击根目录下的启动脚本：
   - **`0_一键启动全部四端演示.bat`**：一键启动全部 4 个独立终端并自动打开浏览器控制台
   - **`1_启动Broker代理.bat`**：单独启动节点 1（MQTT Broker 控制中心 `:8000` / MQTT `:1883`）
   - **`2_启动发布端.bat`**：单独启动节点 2（数据发布端 Publisher `:8001`）
   - **`3_启动订阅端.bat`**：单独启动节点 3（实时订阅监控端 Subscriber `:8002`）
   - **`4_启动数据分析端.bat`**：单独启动节点 4（数据处理与分析预测端 `:8003`）
   - **`停止全部演示进程.bat`**：一键停止全部演示进程与 Mosquitto 服务

> 脚本会自动优先检测本地 `.venv\Scripts\python.exe`，其次检测系统 `python`，无需手动激活虚拟环境。

### 方式 2：打包为独立 Windows `.exe` 可执行文件
```bash
python build_executables.py
```

---

**浏览器启动**：双击 0–4 号 BAT 时，`open_dashboards.cmd` 等待本地端口就绪（最长 60 秒），一键模式统一打开四个标签。优先使用 Chrome，其次 Edge，各自使用 `%LOCALAPPDATA%\TongjiIoTDemo` 下独立的浏览器目录，不更改系统默认设置。两者均不可用时尝试系统关联。页面被关闭时可双击 `open_dashboards.cmd` 重开，无需重启服务。指定 `--no-browser` 可静默运行。直接运行单个 EXE 或 Python 入口则调用系统默认浏览器。

## 二、四端逻辑架构与核心功能

| 逻辑节点 | 启动入口 | 默认端口 | 核心功能 |
| :--- | :--- | :--- | :--- |
| **1. MQTT Broker 代理控制中心** | `1_启动Broker代理.bat` / `run_broker.py` | Web `:8000` / MQTT `:1883` | 托管便携版 Eclipse Mosquitto 2.1.4（内置纯 Python MQTT 3.1.1 备用代理），自动识别本机局域网 IPv4，实时监控报文日志 |
| **2. MQTT 数据发布端 (Publisher)** | `2_启动发布端.bat` / `run_publisher.py` | Web `:8001` | 解析 NDJSON 原始数据、按时间重排与线性插值清洗 49 处缺失值；模拟 5 个嘉定区域经纬度站点；支持 QoS 0/1/2、倍速/单步发布与异常注入 |
| **3. MQTT 实时订阅端 (Subscriber)** | `3_启动订阅端.bat` / `run_subscriber.py` | Web `:8002` | 动态管理 `+`/`#` 通配符主题订阅；提供离线交互式区域传感器位置地图、实时三参数流式曲线与自定义阈值告警 |
| **4. 数据处理与分析预测端** | `4_启动数据分析端.bat` / `run_analysis.py` | Web `:8003` | 独立订阅自动入库至本地 **SQLite**；提供历史趋势与 24h 日周期、Pearson/Spearman 相关性热力图与散点回归、多算法时序拟合与未来预测、CSV 导出 |

---

## 三、联调与验证

- 四个 Web 控制台默认仅在本机监听，端口为 8000–8003。跨主机时只需在可信私有网络放行 Broker 的 TCP 1883，其他电脑在本地控制台填写 Broker 的实际局域网 IP。匿名 MQTT 不适合公网。若确需远程页面访问，可在可信网段通过单端启动脚本传入 `--host 0.0.0.0`，在“配置导航”填远程主机地址。控制接口没有身份验证，请限制访问来源。
- 快捷订阅会替换原过滤器并清空监控缓存。“+ 订阅主题”可追加。仅温度模式需开启分指标发布。极速回放使用 QoS 0 和聚合主题。
- 手动与异常消息用于实时演示，不进入历史库。连续 10 秒无数据或断开连接显示离线，告警保持 6 秒。写库失败时缓存重试，若退出时仍失败，保存在 storage/pending-*.json，需手动恢复。
- 旧版库若包含跨年手动报文，请先导出备份，再在确认无需保留原库时清库并重新导入。快速导入直接读取本地数据，按站点和时间戳更新已有记录。5 站共 41,110 条，其中 ST01 为基准，其余为模拟站。
- 分析页的连续 72 小时回测使用截至 2014-06-05 23 时的观测训练，留出 6 月 6–8 日实测评分。实测温度、湿度、气压 RMSE 分别为 2.134 ℃、9.925 %RH、2.224 hPa。单步 R² 与未来外推分开展示。阴影仅为回测误差参考。

在项目虚拟环境中运行以下命令。端到端测试使用临时库与临时端口，运行结束后只关闭测试启动的服务。

```powershell
python -m unittest discover -s tests -v
python tests/verify_e2e.py
python generate_docs.py
python build_executables.py
python tests/verify_executables.py
python assemble_submission.py
```

打包输出位于 `dist_release/可执行文件/`，四个独立程序及共享目录必须一起保留。组装脚本会在 `最终提交包/` 下创建以组长刘子康的学号和姓名开头的目录，成员分工见该目录下的 `Readme.txt`。提交时将整个目录压缩为同名 RAR 文件，并在另一台电脑上解压检查。

## 四、目录结构

```text
Tongji_IoT_Final_Projcet/
├── 0_一键启动全部四端演示.bat       # 根目录一键启动全部四端
├── 1_启动Broker代理.bat            # 根目录单独启动 Broker
├── 2_启动发布端.bat                # 根目录单独启动发布端
├── 3_启动订阅端.bat                # 根目录单独启动订阅端
├── 4_启动数据分析端.bat            # 根目录单独启动数据分析预测端
├── 停止全部演示进程.bat            # 根目录一键清理停止进程
├── run_broker.py / run_publisher.py / run_subscriber.py / run_analysis.py
├── build_executables.py           # PyInstaller 独立可执行文件构建脚本
├── generate_docs.py               # 自动生成 Word / Markdown 文档脚本
├── requirements.txt               # Python 依赖列表
├── broker/mosquitto/              # 便携版 Eclipse Mosquitto 2.1.4
├── data/                          # 课程原始温/湿/压传感器数据包
├── docs/                          # 需求设计与使用说明文档、Readme、答辩演示指南
├── src/                           # 完整前后端源代码（含离线 ECharts 5.5.1）
└── tests/                         # 四端端到端自动化验证脚本
```
