# 看见校园 CampusSight

面向视障学生的校园识物读字助手：语音/文字提问 + 图片理解 + Function Calling 工具 + TTS 朗读 + 历史记录。

本项目是《智能体开发技术（Python + FastAPI 版）》期末项目，按 `docs/` 中的 SDD 三件套实现。

## 项目组与仓库

- **谢肖**：后端 / 智能体（FastAPI、数据层、会话与图片 API、LLM 客户端、Agent 工具编排、RAG、SSE、后端测试）
- **杨咏欣**：前端 / 交互（页面样式、语音输入、TTS 朗读、图片上传与预览、无障碍设置、演示与录屏、PPT）
- GitHub 仓库：<https://github.com/Dao-nuea/See-school-CampusSight>

## 已实现功能

- 文字提问、SSE 流式回答
- 图片上传/拍照、Pillow 校验与 JPEG 重编码（移除 EXIF）
- 多模态理解：场景/物品描述、可见文字朗读、钱币识别提示
- 智谱 BigModel 免费双模型配置：`GLM-4.7-Flash` 负责工具规划，`GLM-4V-Flash` 负责视觉回答（同一个 API Key、同一个 OpenAI 兼容接口）
- Function Calling 工具：天气（Open-Meteo）、预置校园无障碍路线、校园 FAQ 检索
- 轻量 RAG：SQLite FTS5 trigram + LIKE 兜底
- 浏览器语音识别（Web Speech API）、TTS 朗读/停止/重播/语速
- 会话列表、重命名、删除、历史消息与图片缩略图
- 无障碍：键盘操作、ARIA 标签、焦点样式、大字体、高对比度、状态不只依赖颜色
- 安全：API Key 仅环境变量、工具白名单、模型输出纯文本渲染、上传路径校验

## 验证状态（2026-12-22）

- 真实 API Key 验证：`python -m app.check_llm` 通过——`glm-4.7-flash` 的 Function Calling 通过，`glm-4v-flash` 的图片理解与流式回答通过。
- 端到端 SSE 实测通过：天气工具、校园路线、上传图片读字三个场景。
- 自动化测试：`pytest -q` → 14 passed（模型调用使用 mock，不消耗 API 额度）。
- 原单模型 `GLM-4.6V-Flash` 高峰期实测返回 HTTP 429 / 1305，因此默认改用智谱免费双模型；免费模型仍可能偶发限流，稍后重试即可。

## 先配置 API Key（只填本地）

项目根目录已有一个 `.env`（已被 `.gitignore` 忽略）。打开它，把智谱 API Key 填到这一行：

```dotenv
LLM_API_KEY=在这里粘贴你的Key
```

当前默认是免费双模型配置（其他值已经填好）：

```dotenv
LLM_BASE_URL=https://open.bigmodel.cn/api/paas/v4/
LLM_MODEL=glm-4.6v-flash
LLM_PLANNER_MODEL=glm-4.7-flash
LLM_VISION_MODEL=glm-4v-flash
```

为什么用两个模型：原来选定的单模型 `GLM-4.6V-Flash` 在高峰期会返回 HTTP 429 / 平台过载码 1305；实测后改成两个智谱免费模型分别做“工具规划”和“视觉回答”，仍然只用免费额度。把 `LLM_PLANNER_MODEL`、`LLM_VISION_MODEL` 两行留空即可回到单模型模式。

如果主模型仍然过载，系统会自动依次尝试免费备用模型：规划模型 `glm-4.5-flash` → `glm-4-flash-250414`；视觉模型 `glm-4.1v-thinking-flash` → `glm-4.6v-flash`。这些逻辑在代码里已有默认值，可以用下面的 fallback 变量覆盖。

> 不要把 `.env` 或 API Key 发到聊天、Word、PPT、截图或 Git 里。公开仓库只提交 `.env.example`。

## 启动步骤

在 `campus-sight` 项目根目录执行（Windows）：

```powershell
# 1) 创建并启用虚拟环境
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2) 安装依赖
pip install -r requirements.txt

# 3) 初始化校园种子数据（第一次或重置演示数据时运行）
python -m app.seed

# 4) 启动服务
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

浏览器打开 <http://127.0.0.1:8000>。

如果想先单独确认模型 Key 和 Function Calling 是否正常（不会打印 Key）：

```powershell
python -m app.check_llm
```

如果 PowerShell 禁止激活脚本，可以先执行 `Set-ExecutionPolicy -Scope Process Bypass`，或者直接使用 `.\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000`。

> 本机当前有一个已经安装好依赖的 `.venv` 供开发使用。这个目录不会提交 Git。

推荐使用桌面版 Chrome 或 Edge；语音识别需要允许麦克风权限（`localhost` 允许使用麦克风）。如果浏览器不支持语音识别，仍可以使用文字输入。

## 验证

```powershell
# 自动化测试（使用测试数据库，不调用真实的 LLM API）
pytest -q

# 接口冒烟
Invoke-RestMethod http://127.0.0.1:8000/api/health
```

手动验证一遍主链路：

1. 新建会话，点击“语音提问”说“今天去图书馆要带伞吗？”→ 发送 → 看天气工具调用和流式回答/朗读。
2. 点击“选图/拍照”上传一张带中文文字的照片 → 输入“读一下” → 看文字提取和朗读。
3. 问“从图书馆到教学楼怎么走？”→ 看路线工具调用。
4. 查看历史会话，试一次重命名/删除。
5. 打开“大字体”“高对比度”，试试键盘 Tab 和朗读停止/重播。

OpenAPI 文档：<http://127.0.0.1:8000/docs>。

## 项目结构

```text
campus-sight/
├─ app/
│  ├─ main.py                 # FastAPI 入口、异常处理、静态页面
│  ├─ config.py               # 环境变量配置
│  ├─ db.py                   # SQLite / SQLModel / FTS5 初始化
│  ├─ models.py               # 6 张业务表
│  ├─ schemas.py              # Pydantic 请求/响应模型
│  ├─ seed.py                 # 校园数据种子
│  ├─ routers/                # sessions / images / chat / health
│  ├─ services/               # llm / agent / tools / rag / weather / storage
│  └─ static/                 # 原生 HTML/CSS/JS 前端
├─ data/seed/                 # 校园地点、路线、FAQ 示例数据
├─ tests/                     # pytest + mock LLM
├─ docs/                      # SDD 三件套与图表
├─ requirements.txt
├─ .env.example
├─ .gitignore
└─ README.md
```

## 关键配置

| 变量 | 默认值 | 说明 |
|---|---|---|
| `LLM_BASE_URL` | `https://open.bigmodel.cn/api/paas/v4/` | 智谱 OpenAI 兼容接口 |
| `LLM_API_KEY` | 空 | **只填在 .env 中** |
| `LLM_MODEL` | `glm-4.6v-flash` | 单模型模式的模型；当前未使用（被下面两项覆盖） |
| `LLM_PLANNER_MODEL` | `glm-4.7-flash` | 免费工具规划模型；留空则用 `LLM_MODEL` |
| `LLM_VISION_MODEL` | `glm-4v-flash` | 免费视觉回答模型；留空则用 `LLM_MODEL` |
| `LLM_PLANNER_FALLBACK_MODELS` | `glm-4.5-flash,glm-4-flash-250414` | 规划模型过载时自动尝试的免费备用链（逗号分隔） |
| `LLM_VISION_FALLBACK_MODELS` | `glm-4.1v-thinking-flash,glm-4.6v-flash` | 视觉模型过载时自动尝试的免费备用链（逗号分隔） |
| `LLM_TIMEOUT_SECONDS` | `45` | 模型超时 |
| `LLM_MAX_TOOL_ROUNDS` | `3` | 工具循环上限 |
| `DATABASE_URL` | `sqlite:///./data/app.db` | 本地数据库 |
| `UPLOAD_DIR` | `./uploads` | 本地图片目录 |
| `MAX_UPLOAD_MB` | `8` | 单张图片上限 |
| `WEATHER_CITY` | `武汉` | 天气工具默认城市（可在 `.env` 中改成其他城市） |

## 演示数据

- 图书馆、教学楼、食堂、无障碍服务中心、校门
- 图书馆→教学楼、校门→无障碍服务中心、食堂→图书馆三条路线
- 7 条校园无障碍 FAQ（入口、电梯、卫生间、求助等）
- `samples/` 中有两张演示图片：校园路牌示例、虚构药品标签示例（都在本地上传即可）

重置种子数据：`python -m app.seed`。

## 设计边界

- 这是辅助工具，不替代盲杖、导盲犬、他人协助或专业无障碍服务。
- 药盒/药品标签只读可见原文，不提供剂量、禁忌或相互作用建议。
- 钱币识别仅为图像识别参考，不用于交易确认。
- 校园路线来自预置数据，不是实时导航，也不是实时定位。
- MVP 为单用户、本地部署，没有登录；不要直接暴露到公网。
- 免费模型可能限流或排队；现场演示前请提前测试并准备录屏。

## 排错

- **提示未配置 LLM_API_KEY**：检查项目根目录 `.env` 中 `LLM_API_KEY`，保存后重启 uvicorn。
- **模型超时/限流**：免费模型高峰期可能返回 429/1305，稍等一段时间再发送或错峰演示。当前账户没有付费余额时不要切 `glm-4.6v-flashx`，否则会提示 1113（余额不足）。
- **没有声音或语音按钮不可用**：使用 Chrome/Edge，检查系统麦克风权限和是否通过 `localhost` 访问；可先用文字输入。
- **天气查不到**：检查是否能访问 `api.open-meteo.com`；工具失败时不会编造天气。
- **数据库/表不存在**：运行 `python -m app.seed`；若要重置，可删除 `data/app.db` 后重新 seed。
- **端口被占用**：换一个端口，例如 `uvicorn app.main:app --reload --port 8001`。

## SDD 文档

- [规格说明书](docs/01_规格说明书.docx)
- [技术设计文档](docs/02_技术设计文档.docx)
- [任务清单](docs/03_任务清单.docx)

## 答辩与演示材料

- [答辩 PPT](docs/04_答辩PPT.pptx)（共 13 页，含演讲者备注）
- [答辩 PPT 的 PDF 预览](docs/04_答辩PPT.pdf)
- [2 分钟演示讲稿与逐页讲稿](docs/05_演示讲稿.md)
