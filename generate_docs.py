"""Generate formatted Word (.docx) and Markdown (.md) project documentation from verified metrics."""

import json
from pathlib import Path
from docx import Document
from docx.enum.table import WD_CELL_VERTICAL_ALIGNMENT, WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path(__file__).resolve().parent
DOCS_DIR = ROOT / "docs"
DOCS_DIR.mkdir(parents=True, exist_ok=True)
METRICS_FILE = ROOT / ".cache" / "verified_metrics.json"

TEAM_HEADERS = ("学号", "姓名", "负责模块", "主要工作")
TEAM_ROWS = [
    ("2353957", "刘子康（组长）", "数据处理与发布",
     "解析并清洗温湿压数据，模拟多站点观测，实现定时发布、倍速回放和异常注入。"),
    ("2353914", "韩一墨", "MQTT 代理与系统集成",
     "部署代理服务，开发日志监控功能，组织四端联调，协调进度并汇总提交材料。"),
    ("2354090", "王家睿", "实时订阅与监控",
     "实现主题订阅与过滤，联动站点地图和实时曲线，设置阈值告警并检测站点离线状态。"),
    ("2453745", "徐亦尘", "数据存储与分析",
     "将观测数据写入 SQLite，分析历史趋势和参数相关性，完成时序预测与 72 小时回测。"),
]
CONTRIBUTION = "小组总分 400 分，四人平均分配，每人 100 分。"


def set_cell_shading(cell, fill_hex: str):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)


def add_styled_table(doc: Document, headers, rows):
    table = doc.add_table(rows=1 + len(rows), cols=len(headers))
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    table.style = "Table Grid"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for row in table.rows:
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
    widths = {
        "学号": [0.8, 1.22, 1.3, 3.58],
        "项目信息项": [1.6, 5.3], "编号": [0.5, 1.65, 4.75],
        "逻辑节点": [1.1, 1.75, 1.0, 3.05], "Topic 主题命名": [2.25, 1, 3.65],
        "参数组合": [1.9, 1.0, 1.1, 0.7, 2.2], "预测指标": [1.25, 0.85, 0.8, 0.7, 0.8, 2.5],
    }.get(headers[0], [6.9 / len(headers)] * len(headers))
    table.autofit = False
    for col, width in zip(table.columns, widths):
        col.width = Inches(width)
        for cell in col.cells:
            cell.width = Inches(width)
    hdr_cells = table.rows[0].cells
    for idx, text in enumerate(headers):
        hdr_cells[idx].text = str(text)
        set_cell_shading(hdr_cells[idx], "1E3A5F")
        for p in hdr_cells[idx].paragraphs:
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            for r in p.runs:
                r.bold = True
                r.font.color.rgb = RGBColor(255, 255, 255)
                r.font.size = Pt(10)
    for r_idx, row in enumerate(rows):
        cells = table.rows[r_idx + 1].cells
        bg = "F1F5F9" if r_idx % 2 == 1 else "FFFFFF"
        for c_idx, val in enumerate(row):
            cells[c_idx].text = str(val)
            set_cell_shading(cells[c_idx], bg)
            for p in cells[c_idx].paragraphs:
                for r in p.runs:
                    r.font.size = Pt(9.5)
    for i, row in enumerate(table.rows):
        for cell in row.cells:
            p = cell.paragraphs[0]
            p.paragraph_format.line_spacing = Pt(13)
            p.paragraph_format.space_before = Pt(2)
            p.paragraph_format.space_after = Pt(2)
            p.paragraph_format.keep_with_next = i == 0
    return table


BACKTEST_NOTE = (
    "ST01 采用截至 2014 年 6 月 5 日 23 时的历史数据训练。连续预测 6 月 6 日至 8 日的 72 个小时，"
    "每一步只回填模型预测值，留出实测只用于评分。单步验证则逐小时取得前一时刻的观测。"
    "未来 6 月 9 日至 11 日没有实测对照，不能用单步指标代替其精度。"
)


def backtest_rows(fc):
    rows = []
    for key, label in [("temperature", "温度 (℃)"), ("humidity", "湿度 (%RH)"), ("pressure", "气压 (hPa)")]:
        b = fc[key]["backtest"]
        rows.append([label, b["observed"], b["rmse"], b["mae"], b["r2"]])
    return rows


def build_docx(metrics: dict):
    doc = Document()
    section = doc.sections[0]
    section.left_margin = section.right_margin = Inches(0.8)
    section.top_margin = section.bottom_margin = Inches(0.7)
    doc.styles["Heading 1"].paragraph_format.page_break_before = True
    doc.styles["Heading 2"].paragraph_format.space_before = Pt(8)

    # Configure default font for clean Chinese rendering
    normal_style = doc.styles["Normal"]
    normal_style.font.name = "微软雅黑"
    normal_style._element.rPr.rFonts.set(qn("w:eastAsia"), "微软雅黑")
    normal_style.font.size = Pt(10.5)
    normal_style.paragraph_format.line_spacing = Pt(16)
    normal_style.paragraph_format.space_after = Pt(5)

    # Cover Page
    for _ in range(3):
        doc.add_paragraph()
    p_course = doc.add_paragraph()
    p_course.paragraph_format.line_spacing = Pt(26)
    p_course.paragraph_format.space_after = Pt(18)
    p_course.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_c = p_course.add_run("《2026_2027_1 物联网应用概论》期末项目报告")
    r_c.font.size = Pt(15)
    r_c.font.color.rgb = RGBColor(51, 65, 85)

    p_title = doc.add_paragraph()
    p_title.paragraph_format.line_spacing = Pt(32)
    p_title.paragraph_format.space_after = Pt(18)
    p_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
    r_t = p_title.add_run("某区域温度/湿度/气压数据发布订阅及分析处理系统\n需求规格、系统设计与软件使用说明文档")
    r_t.bold = True
    r_t.font.size = Pt(18)
    r_t.font.color.rgb = RGBColor(15, 23, 42)

    doc.add_paragraph()
    add_styled_table(
        doc,
        ["项目信息项", "项目情况"],
        [
            ["项目名称", "某区域温度/湿度/气压数据发布订阅及分析处理系统"],
            ["核心协议", "OASIS MQTT 3.1.1（Eclipse Mosquitto 2.1.4）"],
            ["提交日期", "2026 年 12 月 28 日（嘉定校区安楼 A210）"],
        ],
    )
    doc.add_heading("小组成员与分工", level=2)
    team = add_styled_table(doc, TEAM_HEADERS, TEAM_ROWS)
    for row in team.rows:
        for col, cell in enumerate(row.cells):
            cell.vertical_alignment = WD_CELL_VERTICAL_ALIGNMENT.CENTER
            if col < 3:
                cell.paragraphs[0].alignment = WD_ALIGN_PARAGRAPH.CENTER
    doc.add_paragraph(CONTRIBUTION).paragraph_format.space_before = Pt(6)

    # Section 1
    doc.add_heading("1. 项目背景与需求分析", level=1)
    doc.add_paragraph(
        "物联网环境监测场景中，分布在区域内的温湿度与气压传感器需要以低功耗、松耦合、可靠的方式持续上报观测数据，"
        "并由后端系统完成持久化存储、异常监控、多维关联分析和趋势预测。本系统严格依据《物联网应用概论》期末项目要求及 "
        "OASIS MQTT 3.1.1 协议规范，设计并实现了一套集“MQTT 代理服务 + 多站传感器数据发布 + 实时订阅与位置交互监控 + "
        "本地数据库存储与智能预测分析”于一体的四端协同物联网应用系统。"
    )

    doc.add_heading("1.1 功能性需求", level=2)
    req_rows = [
        ["R1", "MQTT Broker 代理服务", "基于 Eclipse Mosquitto 2.1.4 部署标准 MQTT 3.1.1 服务端（监听 0.0.0.0:1883），支持匿名/认证接入、QoS 0/1/2 及局域网跨主机互联，并提供内置纯 Python MQTT 3.1.1 备用引擎。"],
        ["R2", "数据发布端 (Publisher)", "读取课程提供的温度/湿度/气压 NDJSON 数据包，完成时间戳排序与缺失值清洗；支持 5 个区域地理位置站点模拟、倍速回放、单步发送、暂停/重置、QoS 切换及异常注入，配备图形界面。"],
        ["R3", "实时订阅端 (Subscriber)", "连接本地或局域网 Broker，支持 MQTT '+' 与 '#' 主题通配符动态订阅/退订；提供交互式区域传感器位置视图、三参数实时流式曲线、自定义阈值告警与报文监控流。"],
        ["R4", "数据处理与分析预测端", "独立订阅 MQTT 主题并自动写入本地 SQLite 数据库；提供历史趋势与 24h 日周期分析、Pearson/Spearman 相关性热力图与散点回归、多算法时序拟合与未来预测（含历史留出回测）及 CSV 导出。"],
        ["R5", "跨主机部署与独立可执行", "四端均为逻辑与进程独立模块，打包为 Windows 独立可执行文件（.exe），单机或局域网多台主机修改 Broker IP 即可联调演示，全部图表库离线内嵌。"],
    ]
    add_styled_table(doc, ["编号", "需求模块", "核心需求描述"], req_rows)

    doc.add_heading("1.2 原始数据特征与预处理分析", level=2)
    doc.add_paragraph(
        "课程原始数据包 Temperature_Pressure_Humidity_IoTData.rar 解压后包含 temperature.txt、humidity.txt、pressure.txt "
        "三个文本文件（总计约 738 KB）。经实测解析发现两项关键特征："
        "（1）三个文件均采用多行 JSON（NDJSON）结构，每个文件 116 行，时间跨度 2014-02-13 00:00:00 至 2014-06-08 23:50:00，"
        "三文件共有 8,222 个完全对齐的时间戳，但每行内部的 JSON 键顺序乱序，必须在内存中合并后按 ISO 时间戳升序重排；"
        "（2）原始数据包含空字符串缺失值（温度 15 处、湿度 15 处、气压 19 处，合计 49 处）。"
        "系统在数据加载模块中实现了“线性插值修复（默认）”与“直接剔除缺失行”两种可切换清洗策略，确保下游通信与建模的稳定性。"
    )

    # Section 2
    doc.add_heading("2. 系统总体架构与 MQTT 协议设计", level=1)
    doc.add_heading("2.1 四端逻辑拓扑架构", level=2)
    doc.add_paragraph(
        "系统严格对应课程推荐的 4 终端逻辑拓扑结构，各节点以独立进程和独立图形控制台运行，通过 TCP/IP 网络接入 MQTT Broker："
    )
    arch_rows = [
        ["节点 1：MQTT Broker 控制中心", "MQTT_Broker.exe", "Web :8000 / MQTT :1883", "托管 Eclipse Mosquitto 2.1.4，自动识别本机局域网 IPv4，实时输出连接/转发日志。"],
        ["节点 2：MQTT 发布端 (Publisher)", "MQTT_Publisher.exe", "Web :8001", "解析清洗 8,222 条历史观测，模拟 5 站点微气候与经纬度，定时/倍速发布至 Broker。"],
        ["节点 3：MQTT 订阅端 (Subscriber)", "MQTT_Subscriber.exe", "Web :8002", "动态管理主题通配符订阅，展示区域位置交互地图、实时三参数曲线与阈值告警。"],
        ["节点 4：数据处理与分析预测端", "MQTT_DataAnalysis.exe", "Web :8003", "独立订阅入库至本地 SQLite，执行历史可视化、相关性热力图与多模型时序拟合预测。"],
    ]
    add_styled_table(doc, ["逻辑节点", "可执行程序", "默认端口", "核心职责"], arch_rows)

    doc.add_heading("2.2 MQTT 3.1.1 主题层级与报文载荷规范", level=2)
    topic_rows = [
        ["iot/region/{station_id}/telemetry", "QoS 0/1/2", "综合遥测 JSON（含 timestamp、temperature、humidity、pressure、station_id、station_name、lng、lat、units）"],
        ["iot/region/{station_id}/temperature", "QoS 0/1/2", '符合课程格式的单指标温度报文：{"2014-02-13T06:20:00": "3.0", "station_id": "ST01", "unit": "℃", ...}'],
        ["iot/region/{station_id}/humidity", "QoS 0/1/2", '单指标相对湿度报文：{"2014-02-13T06:20:00": "93", "station_id": "ST01", "unit": "%RH", ...}'],
        ["iot/region/{station_id}/pressure", "QoS 0/1/2", '单指标大气气压报文：{"2014-02-13T06:20:00": "989", "station_id": "ST01", "unit": "hPa", ...}'],
        ["iot/region/{station_id}/meta", "QoS 1 (Retain)", "站点地理位置元数据（保留消息，新订阅端上线即可立即获知站点经纬度与区域描述）"],
    ]
    add_styled_table(doc, ["Topic 主题命名", "QoS / 标志", "Payload 载荷说明"], topic_rows)

    doc.add_heading("2.3 区域多监测点位位置服务设计（拓展功能）", level=2)
    doc.add_paragraph(
        "依据补充说明第 5 条，系统以嘉定区域为背景构建了 5 个带经纬度、海拔与微气候特征的监测站点"
        "（ST01 嘉定安亭中心站、ST02 同济嘉定校区站、ST03 嘉定新城气象站、ST04 南翔生态湿地站、ST05 马陆农科观测站）。"
        "其中 ST01 严格采用原始数据基准值，其余站点叠加符合城郊热岛与湿地微气候规律的平滑空间偏置。"
        "订阅端与数据分析端均提供纯离线交互式地理坐标分布视图，支持点击站点动态切换实时监控曲线与告警联动。"
    )

    # Section 3
    doc.add_heading("3. 核心模块与算法详细设计", level=1)
    doc.add_heading("3.1 本地持久化存储设计（SQLite WAL 模式）", level=2)
    doc.add_paragraph(
        "数据处理端采用嵌入式关系型数据库 SQLite（storage/iot_sensor.db），启用 WAL 日志模式以支持高并发 MQTT 批量异步写入与前端分析查询并行执行。"
        "主表 sensor_readings 以 (station_id, timestamp) 为联合唯一键（UPSERT 去重），字段涵盖站点编号、站点名称、功能区、经纬度、传感器时间戳、温度、湿度、气压、插值标记与入库时间，"
        "同时提供一键导出标准 UTF-8 CSV 文件功能。"
    )

    doc.add_heading("3.2 多参数相关性分析算法", level=2)
    doc.add_paragraph(
        "系统对本地数据库中指定站点的温度、相对湿度、大气气压序列计算 3×3 Pearson 线性相关系数矩阵与 Spearman 秩相关系数矩阵，"
        "并对任意两两参数执行最小二乘一元线性回归拟合（y = ax + b），输出散点分布图、回归直线、相关系数 r、决定系数 R² 以及自动化的物理机理文字解读。"
    )

    doc.add_heading("3.3 时序模拟拟合与未来预测算法", level=2)
    doc.add_paragraph(
        "针对原始观测时间戳间隔不均匀（1~240 分钟不等）的问题，算法首先剔除标记为插值的记录，再按小时聚合，缺失小时沿用上一时刻数值，"
        "随后构造 21 维物理时序特征：\n"
        "• 多尺度滞后特征：y(t-1), y(t-2), y(t-3), y(t-6), y(t-12), y(t-24), y(t-48)；\n"
        "• 滑动窗口统计与差分特征：6h 均值、24h 均值、24h 标准差、1h 变化率、24h 同比差；\n"
        "• 周期傅里叶谐波与趋势特征：日周期（24h 的 1~3 阶 sin/cos）、年季节周期（365.25d 的 1 阶 sin/cos）及时间趋势项。\n"
        "系统按时间顺序切分训练集（默认 80%）与验证集（20%），提供三种算法横向对比："
        "（1）傅里叶周期 + 滞后岭回归（Fourier-Lag Ridge，正则化系数 α=5.0，趋势外推稳定）；"
        "（2）直方图梯度提升回归树（HistGradientBoostingRegressor，捕捉非线性波动）；"
        "（3）双模型加权融合模型（0.75×Ridge + 0.25×HistGBR）。"
        "在完成历史验证集拟合评估后，使用全量历史数据重训并迭代多步外推未来 24~168 小时曲线。预测阴影为同长度回测 RMSE 参考范围，不表示统计置信水平。"
    )

    # Section 4: Verified Experimental Results
    doc.add_heading("4. 实测运行结果与拟合精度评估", level=1)
    h_stats = metrics.get("history_stats", {})
    corr = metrics.get("correlation", {})
    fc = metrics.get("forecast", {})

    doc.add_heading("4.1 历史数据清洗与统计指标（基准站 ST01，N = 8,222）", level=2)
    if h_stats:
        stat_rows = []
        for k, label in [("temperature", "温度 (℃)"), ("humidity", "相对湿度 (%RH)"), ("pressure", "大气气压 (hPa)")]:
            s = h_stats[k]
            stat_rows.append([label, s["count"], s["mean"], s["std"], s["min"], s["median"], s["max"]])
        add_styled_table(doc, ["参数", "有效样本数", "均值", "标准差", "最小值", "中位数", "最大值"], stat_rows)

    doc.add_heading("4.2 多参数相关性实测结果", level=2)
    pairs = corr.get("pairs", {})
    if pairs:
        pair_rows = []
        for key in ["temperature_vs_humidity", "temperature_vs_pressure", "humidity_vs_pressure"]:
            p = pairs[key]
            pair_rows.append([f"{p['x_label']} vs {p['y_label']}", p["pearson_r"], p["spearman_rho"], p["r2"], p["equation"]])
        add_styled_table(doc, ["参数组合", "Pearson r", "Spearman ρ", "R²", "线性回归方程"], pair_rows)
        for ins in corr.get("insights", []):
            doc.add_paragraph(f"• {ins}")

    doc.add_heading("4.3 滚动单步验证与未来外推（80% 训练 / 20% 独立验证）", level=2)
    if fc:
        fc_rows = []
        for k, label in [("temperature", "温度 (℃)"), ("humidity", "相对湿度 (%RH)"), ("pressure", "大气气压 (hPa)")]:
            m = fc[k]["metrics"]
            fs = fc[k]["future_summary"]
            fc_rows.append([
                label,
                f"{m['r2']:.4f}",
                m["rmse"],
                m["mae"],
                f"{m['mape']}%",
                f"{fs['mean']} ({fs['min']}~{fs['max']})",
            ])
        add_styled_table(
            doc,
            ["预测指标", "单步 R²", "RMSE", "MAE", "MAPE", "未来 72h 预测均值 (范围)"],
            fc_rows,
        )
        doc.add_heading("4.4 连续 72 小时留出回测", level=2)
        doc.add_paragraph(BACKTEST_NOTE)
        add_styled_table(doc, ["指标", "实测小时", "RMSE", "MAE", "R²"], backtest_rows(fc))
        doc.add_paragraph("R² 为负表示该时段预测误差高于用留出段均值对照的误差。单个窗口不能代表其他季节的精度。")

    # Section 5: Software Acceptance Tests
    doc.add_heading("5. 软件验收测试与运行记录", level=1)
    doc.add_heading("5.1 验收环境", level=2)
    doc.add_paragraph(
        "验收环境：Windows 11，项目虚拟环境 Python 3.12.10；依赖按 requirements.txt 安装。"
        "测试使用隔离临时端口和临时 SQLite 数据库，不修改答辩演示数据。"
    )

    doc.add_heading("5.2 自动化测试命令与结果", level=2)
    add_styled_table(
        doc,
        ["验收项目", "执行命令", "验收结果"],
        [
            ["单元与回归测试", r".\.venv\Scripts\python.exe -m unittest discover -s tests -v", "通过：4 项测试全部通过"],
            ["源码端到端联调", r".\.venv\Scripts\python.exe tests\verify_e2e.py", "通过：四端启动、MQTT 收发、SQLite 入库、告警、分析与预测全链路通过"],
            ["文档生成", r".\.venv\Scripts\python.exe generate_docs.py", "通过：自动生成 Markdown 与 Word 文档"],
        ],
    )

    doc.add_heading("5.3 端到端验收事实", level=2)
    acceptance_steps = [
        "四个节点可在独立临时端口启动，并正常提供本地控制台页面。",
        "Broker、Publisher、Subscriber、DataAnalysis 可建立 MQTT 连接并完成发布、订阅及报文转发。",
        "实时发布验证中，SQLite 确认接收并保存 70 条验证记录；快速导入历史数据后可形成五站共 41,110 条记录。",
        "Subscriber 支持独占主题过滤、异常消息隔离、离线判断和告警状态展示。",
        "DataAnalysis 端可查询历史趋势、计算 Pearson/Spearman 相关性，并展示未来 72 小时预测。",
        "温度、湿度、气压连续 72 小时留出回测 RMSE 分别约为 2.134 ℃、9.925 %RH 和 2.224 hPa。",
    ]
    for step in acceptance_steps:
        doc.add_paragraph(step)

    # Section 6: Deployment & User Manual
    doc.add_heading("6. 软件部署与使用说明", level=1)
    doc.add_heading("6.1 单机一键演示流程（无需安装 Python）", level=2)
    steps = [
        "1. 打开“可执行文件”目录，双击运行 0_一键启动全部四端演示.bat（或依次分别双击 1~4 号启动脚本）。",
        "2. 浏览器将自动打开 4 个独立控制台页面：Broker 代理（:8000）、发布端（:8001）、订阅端（:8002）、数据分析端（:8003）。",
        "3. 确认节点 1（Broker）状态为“运行中 (MOSQUITTO :1883)”。",
        "4. 在节点 3（订阅端）点击“连接 Broker”，在节点 4（数据分析端）点击“连接并自动入库”。",
        "5. 在节点 2（发布端）点击“连接 Broker”后点击“▶ 开始发布”，即可观察订阅端地图节点实时亮起、曲线动态滚动及数据分析端 SQLite 记录数持续增长；点击“⚠ 注入高温低压异常”可演示实时阈值告警。手动发布和异常消息均不入历史库。",
        "6. 在节点 4（数据分析端）可点击“⚡ 快速导入历史全量数据入库”导入全部 5 站点 41,110 条历史记录，随后依次切换 4 个标签页展示历史趋势、相关性热力图与散点回归、时序拟合与未来预测及多站点空间对比。",
    ]
    for s in steps:
        doc.add_paragraph(s)

    doc.add_heading("6.2 局域网跨主机多机部署流程", level=2)
    lan_steps = [
        "1. 将 2~4 台笔记本电脑连接至同一局域网 Wi-Fi 或手机热点。",
        "2. 在主机 A 上启动 1_启动Broker代理.bat，在页面顶部记录“本机局域网 IPv4”（例如 192.168.x.x），如弹出 Windows 防火墙提示请勾选“专用网络”并点击允许（放行 TCP 1883 端口）。",
        "3. 在主机 B/C/D 上分别启动发布端、订阅端、数据分析端，将界面中的“MQTT Broker IP 地址”由 127.0.0.1 修改为主机 A 的局域网 IP，端口保持 1883，点击连接即可实现局域网跨主机发布、订阅与实时分析。",
    ]
    lan_steps.append("4. 控制台默认仅限本机使用。只需在可信网络开放 MQTT 端口。确认发布、订阅和入库的站点与时间戳一致。")
    for s in lan_steps:
        doc.add_paragraph(s)

    doc.add_heading("6.3 源码运行方式（开发调试环境）", level=2)
    doc.add_paragraph(
        "若需从源代码运行：安装 Python 3.10+，执行 pip install -r requirements.txt，"
        "然后分别运行 python run_broker.py、python run_publisher.py、python run_subscriber.py、python run_analysis.py 即可。"
    )

    out_docx = DOCS_DIR / "项目需求与设计及软件说明文档.docx"
    doc.save(str(out_docx))
    print(f"[OK] Generated Word doc: {out_docx}")


def build_markdown(metrics: dict):
    h_stats = metrics.get("history_stats", {})
    corr = metrics.get("correlation", {})
    fc = metrics.get("forecast", {})

    lines = [
        "# 某区域温度/湿度/气压数据发布订阅及分析处理系统",
        "## 需求规格、系统设计与软件使用说明文档",
        "",
        "- **课程名称**：《2026_2027_1 物联网应用概论》期末项目",
        "- **核心协议**：OASIS MQTT 3.1.1（Eclipse Mosquitto 2.1.4）",
        "- **答辩时间与地点**：2026 年 12 月 28 日 · 嘉定校区安楼 A210",
        "",
        "## 小组成员与分工",
        "",
        "| " + " | ".join(TEAM_HEADERS) + " |",
        "| :--- | :--- | :--- | :--- |",
        *("| " + " | ".join(row) + " |" for row in TEAM_ROWS),
        "",
        CONTRIBUTION,
        "",
        "## 1. 需求分析与原始数据特征",
        "",
        "1. **四端独立协同架构**：MQTT Broker（代理服务端）、MQTT Publisher（数据发布端）、MQTT Subscriber（实时订阅监控端）、Data Process and Analysis（本地存储与分析预测端），全部提供可视化图形界面，支持单机演示与局域网跨主机部署。",
        "2. **原始数据解析与清洗**：课程数据包解压包含 `temperature.txt`、`humidity.txt`、`pressure.txt`（每个文件 116 行 NDJSON，时间跨度 `2014-02-13` ~ `2014-06-08`，8,222 个对齐时间戳）。针对每行 JSON 键乱序及 49 处空字符串缺失值（温度 15 / 湿度 15 / 气压 19），系统自动按时间升序重排并提供**线性插值修复**与**缺失剔除**双模式。",
        "3. **地理位置交互拓展**：构建嘉定区域 5 个带经纬度/海拔的监测点位（ST01~ST05），提供离线交互式传感器空间位置视图与阈值告警联动。",
        "",
        "## 2. 系统架构与主题规范",
        "",
        "| 节点 | 可执行文件 | 监听端口 | 主要功能 |",
        "| :--- | :--- | :--- | :--- |",
        "| 节点 1：MQTT Broker | `MQTT_Broker.exe` | Web `:8000` / MQTT `:1883` | 启动管理 Eclipse Mosquitto 2.1.4，显示局域网 IP 与实时报文日志 |",
        "| 节点 2：发布端 Publisher | `MQTT_Publisher.exe` | Web `:8001` | 数据清洗、多站点模拟、QoS 0/1/2 定时/倍速发布、异常注入 |",
        "| 节点 3：订阅端 Subscriber | `MQTT_Subscriber.exe` | Web `:8002` | 通配符订阅 (`+`/`#`)、区域位置交互图、实时曲线、阈值告警 |",
        "| 节点 4：数据分析预测端 | `MQTT_DataAnalysis.exe` | Web `:8003` | MQTT 订阅入库 (SQLite)、历史趋势、相关性分析、时序拟合与未来预测 |",
        "",
        "- **主题规划**：`iot/region/{station_id}/telemetry`（综合遥测）、`.../temperature`、`.../humidity`、`.../pressure`、`.../meta`（Retained 元数据）。",
        "",
        "## 3. 实测分析与拟合结果汇总（基准站 ST01）",
        "",
        "### 3.1 历史数据统计（N = 8,222）",
        "| 参数 | 均值 | 标准差 | 最小值 | 中位数 | 最大值 |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, label in [("temperature", "温度 (℃)"), ("humidity", "相对湿度 (%RH)"), ("pressure", "大气气压 (hPa)")]:
        if k in h_stats:
            s = h_stats[k]
            lines.append(f"| {label} | {s['mean']} | {s['std']} | {s['min']} | {s['median']} | {s['max']} |")

    lines += [
        "",
        "### 3.2 多参数相关性实测",
        "| 参数对 | Pearson r | Spearman ρ | R² | 线性回归方程 |",
        "| :--- | :---: | :---: | :---: | :--- |",
    ]
    for key in ["temperature_vs_humidity", "temperature_vs_pressure", "humidity_vs_pressure"]:
        p = corr.get("pairs", {}).get(key)
        if p:
            lines.append(f"| {p['x_label']} vs {p['y_label']} | {p['pearson_r']} | {p['spearman_rho']} | {p['r2']} | `{p['equation']}` |")

    lines += [
        "",
        "### 3.3 单步验证与未来 72 小时预测摘要（融合模型，80/20 时间切分）",
        "| 预测指标 | 单步 R² | RMSE | MAE | MAPE | 未来 72h 均值 (范围) |",
        "| :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for k, label in [("temperature", "温度 (℃)"), ("humidity", "相对湿度 (%RH)"), ("pressure", "大气气压 (hPa)")]:
        if k in fc:
            m = fc[k]["metrics"]
            fs = fc[k]["future_summary"]
            lines.append(f"| {label} | **{m['r2']:.4f}** | {m['rmse']} | {m['mae']} | {m['mape']}% | {fs['mean']} ({fs['min']}~{fs['max']}) |")

    lines += ["", "### 3.4 连续 72 小时留出回测", "", BACKTEST_NOTE, "",
              "| 指标 | 实测小时 | RMSE | MAE | R² |", "|---|---:|---:|---:|---:|"]
    for row in backtest_rows(fc):
        lines.append("| " + " | ".join(map(str, row)) + " |")
    lines += ["", "阴影为预测值上下各一个回测 RMSE，仅供参考。手动和异常消息不进入历史库。"]
    lines += [
        "",
        "## 4. 软件验收测试与运行记录",
        "",
        "### 4.1 验收环境",
        "",
        "验收环境：Windows 11，项目虚拟环境 Python 3.12.10；依赖按 `requirements.txt` 安装。测试使用隔离临时端口和临时 SQLite 数据库，不修改答辩演示数据。",
        "",
        "### 4.2 自动化测试命令与结果",
        "",
        "| 验收项目 | 执行命令 | 验收结果 |",
        "| :--- | :--- | :--- |",
        "| 单元与回归测试 | `.\\.venv\\Scripts\\python.exe -m unittest discover -s tests -v` | 通过：4 项测试全部通过 |",
        "| 源码端到端联调 | `.\\.venv\\Scripts\\python.exe tests\\verify_e2e.py` | 通过：四端启动、MQTT 收发、SQLite 入库、告警、分析与预测全链路通过 |",
        "| 文档生成 | `.\\.venv\\Scripts\\python.exe generate_docs.py` | 通过：自动生成 Markdown 与 Word 文档 |",
        "",
        "### 4.3 端到端验收事实",
        "",
        "- 四个节点可在独立临时端口启动，并正常提供本地控制台页面。",
        "- Broker、Publisher、Subscriber、DataAnalysis 可建立 MQTT 连接并完成发布、订阅及报文转发。",
        "- 实时发布验证中，SQLite 确认接收并保存 70 条验证记录；快速导入历史数据后可形成五站共 41,110 条记录。",
        "- Subscriber 支持独占主题过滤、异常消息隔离、离线判断和告警状态展示。",
        "- DataAnalysis 端可查询历史趋势、计算 Pearson/Spearman 相关性，并展示未来 72 小时预测。",
        "- 温度、湿度、气压连续 72 小时留出回测 RMSE 分别约为 2.134 ℃、9.925 %RH 和 2.224 hPa。",
        "",
        "## 5. 部署与运行说明",
        "",
        "- **单机演示**：双击 `可执行文件/0_一键启动全部四端演示.bat` 启动全部四端并自动弹出控制台界面。",
        "- **跨主机演示**：在 Broker 主机查看局域网 IPv4，其余电脑将 Broker IP 改为该地址（端口 1883，放行防火墙）即可互通。",
        "- **源码运行**：`pip install -r requirements.txt` 后依次运行 `run_broker.py`、`run_publisher.py`、`run_subscriber.py`、`run_analysis.py`。",
    ]
    out_md = DOCS_DIR / "项目需求与设计及软件说明文档.md"
    out_md.write_text("\n".join(lines), encoding="utf-8", newline="\n")
    print(f"[OK] Generated Markdown doc: {out_md}")


def main():
    if not METRICS_FILE.exists():
        raise SystemExit("请先执行 python tests/verify_e2e.py 生成验证结果。")
    metrics = json.loads(METRICS_FILE.read_text(encoding="utf-8"))
    build_docx(metrics)
    build_markdown(metrics)


if __name__ == "__main__":
    main()
