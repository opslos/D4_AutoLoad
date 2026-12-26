# D4-AutoCraft（暗黑核智构助手）

面向《暗黑破坏神4》国服（简体中文环境）的**纯视觉、低占用、Local-First**桌面构筑与配装辅助软件，以 **暗黑核（d2core.com/d4）** 为核心数据源，采用 **Python (FastAPI + RapidOCR) + Tauri v2 (Rust) + React (TypeScript)** 架构。

> **安全与性能原则**
> - **100% 纯视觉零侵入**：零内存读取、零进程注入、零模拟键鼠点击，完全基于屏幕捕获、OCR/CV 识别与透明鼠标穿透悬浮窗。
> - **极低 CPU / 内存占用**：按需热键触发截屏（空闲 `0%` CPU）、ONNX 线程受限、空闲 5 分钟自动卸载 OCR 模型（空闲常驻约 `67 MB` RAM，OCR 峰值约 `137 MB`）。
> - **无需云服务器**：纯本地运行，暗黑核 BD 与简中词典直接按需同步并缓存于本地 SQLite / JSON。

---

## 已实现功能（Phase 1 – Phase 3）

### Phase 1：暗黑核解析 + 国服高速 OCR + 等效词条知识库
- **暗黑核 BD 直连解析**：直接粘贴 `https://www.d2core.com/d4/planner?bd=xxxx&var=N` 链接，自动解析全变体装备目标、威能、暗金、太古/回火/嬗变/精造、镶孔符文与巅峰盘（支持 1-indexed `var` 变体对齐）。
- **国服简中纯视觉 OCR**：自适应 1080P / 2K / `3440×1440` 带鱼屏无边框窗口，自动定位装备悬浮窗，识别装备名、稀有度、物品强度、S16 品质、太古星标、精造色阶与折行词条。
- **全词条等效推理知识库**（`packages/gamedata/affix_knowledge.json`）：内置 55+ 核心概念、186+ 简中别名、15 组槽位与 BD 主输出元素感知等效规则（如 `全伤害增倍` ↔ `单体/主元素伤害增倍`、全职业资源同义、全局冷却/抗性/减伤/技能大类上位覆盖）。

### Phase 2：全身装备快照与四维量化差距诊断
- **本地角色快照**：保存身上各槽位对比结果与 9 项人物面板属性（护甲/全抗/暴击/攻速/冷却/生命/主属性/巅峰点/雕文均级）。
- **四维量化雷达图**：综合评估 **机制完整度、关键阈值达标率（8 项硬阈值审计）、部位加权装备质量分、等效 DPS 乘区达成率**。
- **木桶短板 ROI 提升榜**：按预期提升收益排序，给出国服针对性刷取/赌博/精造建议。

### Phase 3：巅峰盘与技能树纯视觉领航
- **21×21 旋转巅峰盘可视化**：按 `0° / 90° / 180° / 270°` 精准旋转并高亮起始/连接门/雕文槽/传奇/稀有/魔法/普通节点。
- **点数预算智能裁剪器**：当实际巅峰点数不足 BD 满点时，在连通图上自动优先保留所有雕文槽、传奇节点与跨盘连接。
- **变体巅峰差量对比（Diff）** & **技能栏核对清单** & **点选进度持久化**。
- **双模式透明穿透悬浮窗**：
  - `F9`：游戏内悬停装备实时打分 HUD
  - `F10`：巅峰盘纯视觉领航 HUD 切换下一块盘
  - `F8`：随时显示/隐藏悬浮窗（支持主界面一键切换“拖动定位 / 锁定穿透”）

---

## 目录结构

```text
├── apps/desktop/              # Tauri v2 (Rust) + React + TypeScript + TailwindCSS
├── services/engine/           # Python 3.12 隔离引擎 (FastAPI + RapidOCR + OpenCV + SQLite)
├── packages/gamedata/         # 词条等效知识库 (affix_knowledge.json) 与国服简中词典缓存
├── tests/fixtures/            # 国服实机截图回归测试样本
├── dev.ps1                    # 一键启动 Tauri 原生桌面端（自动拉起本地 Python 引擎）
└── dev_web.ps1                # 仅启动浏览器调试模式（无需 Rust 编译）
```

---

## 快速启动（Windows）

### 前置依赖
- Node.js 20+ LTS
- Rust stable + Visual Studio Build Tools（勾选「使用 C++ 的桌面开发」）
- `uv` 或 Python 3.12（项目默认使用独立虚拟环境 `services/engine/.venv`，不污染系统 Python）

### 安装与运行
```powershell
# 1. 安装后端依赖（在项目独立虚拟环境中）
uv venv services\engine\.venv --python 3.12
uv pip install -r services\engine\pyproject.toml --python services\engine\.venv\Scripts\python.exe

# 2. 安装前端依赖
Set-Location apps\desktop
npm install
Set-Location ..\..

# 3. 启动桌面端 + 透明穿透悬浮窗
.\dev.ps1
```

### 运行测试
```powershell
Set-Location services\engine
.\.venv\Scripts\pytest.exe -v
```
