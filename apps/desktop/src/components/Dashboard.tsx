import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";
import {
  Activity,
  BarChart3,
  BookOpen,
  Cpu,
  Download,
  Eye,
  Layers,
  Lock,
  Move,
  RefreshCw,
  Save,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Trash2,
  Unlock,
  Upload,
} from "lucide-react";
import { api } from "../api";
import { Phase2Panel } from "./Phase2Panel";
import { Phase3ParagonPanel } from "./Phase3ParagonPanel";
import type {
  BuildSummary,
  CompareResult,
  HealthStatus,
  HudParagonData,
  KnowledgeOverview,
  ParagonPlanResult,
  UnifiedBuild,
} from "../types";

const DEFAULT_URL = "https://www.d2core.com/d4/planner?bd=25pV&var=6";

const RARITY_BORDER: Record<string, string> = {
  mythic: "border-purple-500/60 bg-purple-950/20",
  unique: "border-amber-600/60 bg-amber-950/20",
  legendary: "border-orange-500/50 bg-orange-950/15",
  rare: "border-yellow-500/40 bg-yellow-950/10",
  unknown: "border-zinc-700 bg-zinc-900/60",
};

const RARITY_TAG: Record<string, { label: string; cls: string }> = {
  mythic: { label: "神话暗金", cls: "bg-purple-500/20 text-purple-300" },
  unique: { label: "暗金", cls: "bg-amber-500/20 text-amber-300" },
  legendary: { label: "传奇", cls: "bg-orange-500/20 text-orange-300" },
  rare: { label: "稀有", cls: "bg-yellow-500/20 text-yellow-300" },
  unknown: { label: "未知", cls: "bg-zinc-700 text-zinc-300" },
};

const isTauri = typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;

export function Dashboard() {
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [builds, setBuilds] = useState<BuildSummary[]>([]);
  const [currentBuild, setCurrentBuild] = useState<UnifiedBuild | null>(null);
  const [demoFixtures, setDemoFixtures] = useState<{ name: string; label: string }[]>([]);
  const [urlInput, setUrlInput] = useState(DEFAULT_URL);
  const [busyMsg, setBusyMsg] = useState<string | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [activeTab, setActiveTab] = useState<
    "gear" | "diagnosis" | "paragon" | "vision" | "knowledge"
  >("gear");
  const [selectedParagonBoardIdx, setSelectedParagonBoardIdx] = useState(0);
  const paragonContextRef = useRef<{
    plan: ParagonPlanResult;
    completedNodes: string[];
  } | null>(null);
  const [snapshotSaveToast, setSnapshotSaveToast] = useState<string | null>(null);
  const [knowledge, setKnowledge] = useState<KnowledgeOverview | null>(null);
  const [kbQuery, setKbQuery] = useState("");
  const [eqScanInput, setEqScanInput] = useState("x13% 全伤害增倍");
  const [eqTargetInput, setEqTargetInput] = useState("x10% 火焰伤害增倍");
  const [eqSlotInput, setEqSlotInput] = useState("5");
  const [eqTestRes, setEqTestRes] = useState<{
    matched: boolean;
    weight: number;
    reason_zh: string;
    build_elements: string[];
  } | null>(null);
  const [scanResult, setScanResult] = useState<CompareResult | null>(null);
  const [manualSlot, setManualSlot] = useState<string>("");
  const [hudVisible, setHudVisible] = useState(false);
  const [hudLocked, setHudLocked] = useState(true);
  const [hudFollowCursor, setHudFollowCursor] = useState(true);

  const refreshAll = useCallback(async () => {
    try {
      const [h, list, demos, kb] = await Promise.all([
        api.health(),
        api.listBuilds(),
        api.listDemoFixtures().catch(() => []),
        api.getKnowledge().catch(() => null),
      ]);
      setHealth(h);
      setBuilds(list);
      setDemoFixtures(demos);
      if (kb) setKnowledge(kb);
      const active = list.find((b) => b.is_active) || list[0];
      if (active) {
        const detail = await api.getBuild(active.bd_id);
        setCurrentBuild(detail);
      } else {
        setCurrentBuild(null);
      }
      setErrorMsg(null);
    } catch (e) {
      setErrorMsg(`无法连接本地 Python 视觉引擎 (${(e as Error).message})`);
    }
  }, []);

  useEffect(() => {
    document.body.classList.add("dashboard-mode");
    let cancelled = false;
    let attempts = 0;

    const bootConnect = async () => {
      try {
        await api.health();
        if (!cancelled) {
          setBusyMsg(null);
          await refreshAll();
        }
      } catch {
        attempts += 1;
        if (!cancelled && attempts < 10) {
          setBusyMsg("正在拉起本地低占用 Python 视觉引擎...");
          setTimeout(bootConnect, 700);
        } else if (!cancelled) {
          setBusyMsg(null);
          await refreshAll();
        }
      }
    };
    bootConnect();

    // Low-overhead health poll only every 15s (zero CPU impact)
    const timer = setInterval(() => {
      api.health().then(setHealth).catch(() => {});
    }, 15000);
    return () => {
      cancelled = true;
      document.body.classList.remove("dashboard-mode");
      clearInterval(timer);
    };
  }, [refreshAll]);

  const pushResultToHud = useCallback(
    async (res: CompareResult, repositionToCursor: boolean) => {
      if (!isTauri) return;
      await invoke("push_hud_payload", { payload: { mode: "gear", data: res } });
      if (repositionToCursor && hudFollowCursor && (res.cursor_x > 0 || res.cursor_y > 0)) {
        const screenW = window.screen.width || 3440;
        const screenH = window.screen.height || 1440;
        const preferredX =
          res.cursor_x + 480 < screenW ? res.cursor_x + 28 : Math.max(20, res.cursor_x - 468);
        const preferredY = Math.max(20, Math.min(res.cursor_y - 40, screenH - 440));
        await invoke("show_hud_at", { x: preferredX, y: preferredY });
      } else {
        await invoke("show_hud");
      }
      setHudVisible(true);
    },
    [hudFollowCursor]
  );

  const pushParagonToHud = useCallback(
    async (data: HudParagonData, openWindow = true) => {
      if (!isTauri) return;
      await invoke("push_hud_payload", { payload: { mode: "paragon", data } });
      if (openWindow) {
        await invoke("show_hud");
        setHudVisible(true);
      }
    },
    []
  );

  const handleParagonContextChange = useCallback(
    (ctx: { plan: ParagonPlanResult; completedNodes: string[] }) => {
      paragonContextRef.current = ctx;
    },
    []
  );

  const handleCycleParagonBoard = useCallback(async () => {
    try {
      let ctx = paragonContextRef.current;
      if (
        !ctx ||
        (currentBuild &&
          (ctx.plan.bd_id !== currentBuild.bd_id ||
            ctx.plan.variant_index !== currentBuild.active_variant_index))
      ) {
        const [plan, prog] = await Promise.all([
          api.getParagonPlan(currentBuild?.bd_id, currentBuild?.active_variant_index),
          api
            .getParagonProgress(currentBuild?.bd_id, currentBuild?.active_variant_index)
            .catch(() => null),
        ]);
        ctx = { plan, completedNodes: prog?.completed_nodes ?? [] };
        paragonContextRef.current = ctx;
      }
      if (!ctx.plan.boards.length) return;
      const total = ctx.plan.boards.length;
      const nextIdx = (selectedParagonBoardIdx + 1) % total;
      setSelectedParagonBoardIdx(nextIdx);
      const board = ctx.plan.boards[nextIdx];
      const step = ctx.plan.steps[nextIdx];
      await pushParagonToHud(
        {
          board,
          board_index: nextIdx,
          total_boards: total,
          budget_points: ctx.plan.budget_points,
          allocated_points: ctx.plan.allocated_points,
          step_title: step?.title || `#${nextIdx + 1} ${board.board_name}`,
          completed_nodes: ctx.completedNodes,
        },
        true
      );
    } catch (e) {
      setErrorMsg(`切换巅峰盘失败: ${(e as Error).message}`);
    }
  }, [currentBuild, pushParagonToHud, selectedParagonBoardIdx]);

  const handleSaveScanToSnapshot = useCallback(
    async (res: CompareResult) => {
      if (!currentBuild) return;
      const slotId = res.slot_id || res.scanned_item.slot_guess || undefined;
      if (!slotId) {
        setErrorMsg("当前识别结果缺少有效槽位，请先在上方手动选择对比槽位。");
        return;
      }
      setBusyMsg("正在写入全身快照...");
      setErrorMsg(null);
      try {
        await api.saveSnapshotSlot({
          bd_id: currentBuild.bd_id,
          variant_index: currentBuild.active_variant_index,
          slot_id: slotId,
          compare_result: res,
        });
        setSnapshotSaveToast(
          `已将【${res.scanned_item.raw_name || res.slot_label}】存入【${res.slot_label || slotId}】全身快照`
        );
        window.setTimeout(() => setSnapshotSaveToast(null), 3000);
      } catch (e) {
        setErrorMsg(`存入全身快照失败: ${(e as Error).message}`);
      } finally {
        setBusyMsg(null);
      }
    },
    [currentBuild]
  );

  const handleHoverScan = useCallback(async () => {
    setBusyMsg("正在纯视觉识别鼠标悬停装备...");
    setErrorMsg(null);
    try {
      // Briefly hide our own HUD before capturing so we never scan our own floating window
      if (isTauri && hudVisible) {
        await invoke("hide_hud");
        await new Promise((r) => setTimeout(r, 60));
      }
      const res = await api.scanHover(manualSlot || undefined);
      setScanResult(res);
      setActiveTab("vision");
      await pushResultToHud(res, true);
      api.health().then(setHealth).catch(() => {});
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusyMsg(null);
    }
  }, [hudVisible, manualSlot, pushResultToHud]);

  useEffect(() => {
    if (!isTauri) return;
    let unlistenScan: (() => void) | undefined;
    let unlistenParagon: (() => void) | undefined;
    listen("hotkey:scan", () => {
      handleHoverScan();
    }).then((fn) => {
      unlistenScan = fn;
    });
    listen("hotkey:paragon_next", () => {
      handleCycleParagonBoard();
    }).then((fn) => {
      unlistenParagon = fn;
    });
    return () => {
      if (unlistenScan) unlistenScan();
      if (unlistenParagon) unlistenParagon();
    };
  }, [handleHoverScan, handleCycleParagonBoard]);

  const handleImport = async () => {
    if (!urlInput.trim()) return;
    setBusyMsg("正在解析暗黑核 BD 与简中词典...");
    setErrorMsg(null);
    try {
      const imported = await api.importBuild(urlInput.trim());
      setCurrentBuild(imported);
      await refreshAll();
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusyMsg(null);
    }
  };

  const handleSelectBuild = async (bdId: string, variantIdx: number) => {
    setBusyMsg("正在切换当前激活 BD...");
    try {
      await api.setActiveBuild(bdId, variantIdx);
      const detail = await api.getBuild(bdId);
      setCurrentBuild(detail);
      setSelectedParagonBoardIdx(0);
      paragonContextRef.current = null;
      await refreshAll();
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusyMsg(null);
    }
  };

  const handleDeleteBuild = async (bdId: string) => {
    await api.deleteBuild(bdId);
    await refreshAll();
  };

  const handleUploadImage = async (file: File) => {
    setBusyMsg("正在运行 RapidOCR 识别装备截图...");
    setErrorMsg(null);
    try {
      const res = await api.scanImage(file, manualSlot || undefined);
      setScanResult(res);
      setActiveTab("vision");
      await pushResultToHud(res, false);
      api.health().then(setHealth).catch(() => {});
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusyMsg(null);
    }
  };

  const handleRunDemoFixture = async (filename: string) => {
    setBusyMsg(`正在用真实国服截图 (${filename}) 演示纯视觉 OCR 与悬浮窗...`);
    setErrorMsg(null);
    try {
      const res = await api.scanDemoFixture(filename, manualSlot || undefined);
      setScanResult(res);
      setActiveTab("vision");
      await pushResultToHud(res, false);
      api.health().then(setHealth).catch(() => {});
    } catch (e) {
      setErrorMsg((e as Error).message);
    } finally {
      setBusyMsg(null);
    }
  };

  const handleUnloadOcr = async () => {
    await api.unloadOcr();
    const h = await api.health();
    setHealth(h);
  };

  const handleToggleHud = async () => {
    if (!isTauri) {
      setErrorMsg("当前在浏览器模式运行，透明穿透悬浮窗需通过 Tauri 桌面客户端启动 (dev.ps1)。");
      return;
    }
    const visible = await invoke<boolean>("toggle_hud");
    setHudVisible(visible);
  };

  const handleToggleHudLock = async () => {
    if (!isTauri) return;
    const nextLocked = !hudLocked;
    await invoke("set_hud_click_through", { ignore: nextLocked });
    setHudLocked(nextLocked);
    if (!hudVisible) {
      await invoke("show_hud");
      setHudVisible(true);
    }
  };

  const activeVariant = useMemo(() => {
    if (!currentBuild || !currentBuild.variants.length) return null;
    return currentBuild.variants[currentBuild.active_variant_index] || currentBuild.variants[0];
  }, [currentBuild]);

  const sortedGearSlots = useMemo(() => {
    if (!activeVariant) return [];
    return Object.values(activeVariant.gear).sort(
      (a, b) => Number(a.slot_id) - Number(b.slot_id)
    );
  }, [activeVariant]);

  return (
    <div className="flex h-screen flex-col bg-[#0b0d12] text-zinc-100">
      {/* Top Status Bar */}
      <header className="flex flex-wrap items-center justify-between gap-3 border-b border-zinc-800/90 bg-zinc-950/90 px-5 py-3">
        <div className="flex items-center gap-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-lg bg-gradient-to-br from-amber-500 to-rose-600 font-black text-zinc-950 shadow-lg">
            D4
          </div>
          <div>
            <div className="flex items-center gap-2">
              <h1 className="text-base font-bold tracking-tight">D4-AutoCraft 暗黑核智构助手</h1>
              <span className="inline-flex items-center gap-1 rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
                <ShieldCheck className="h-3 w-3" /> 纯视觉零侵入
              </span>
            </div>
            <p className="text-xs text-zinc-400">
              Phase 1-3 · 暗黑核直连 + 四维量化诊断 + 巅峰纯视觉领航 + 双模穿透 HUD（F9 扫描 / F10 切盘 / F8 显隐）
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs">
          {health && (
            <div className="flex items-center gap-2.5 rounded-lg border border-zinc-800 bg-zinc-900/80 px-3 py-1.5">
              <span className="flex items-center gap-1 text-zinc-300">
                <Cpu className="h-3.5 w-3.5 text-sky-400" />
                内存: <strong className="text-zinc-100">{health.vision.rss_mb} MB</strong>
              </span>
              <span className="text-zinc-700">|</span>
              <span className="flex items-center gap-1 text-zinc-300">
                <Activity className="h-3.5 w-3.5 text-amber-400" />
                OCR: {health.vision.ocr_loaded ? "活跃(2线程)" : "休眠(0占用)"}
              </span>
              {health.vision.ocr_loaded && (
                <button
                  onClick={handleUnloadOcr}
                  className="rounded bg-zinc-800 px-1.5 py-0.5 text-[11px] text-zinc-300 hover:bg-zinc-700"
                >
                  释放
                </button>
              )}
            </div>
          )}

          <button
            onClick={handleToggleHud}
            className={`inline-flex items-center gap-1.5 rounded-lg border px-3 py-1.5 font-medium ${
              hudVisible
                ? "border-amber-500/70 bg-amber-500/15 text-amber-300"
                : "border-zinc-700 bg-zinc-900 text-zinc-200 hover:border-amber-500/60"
            }`}
          >
            <Eye className="h-3.5 w-3.5" /> {hudVisible ? "隐藏悬浮窗 (F8)" : "开启悬浮窗 (F8)"}
          </button>

          {isTauri && (
            <button
              onClick={handleToggleHudLock}
              className={`inline-flex items-center gap-1.5 rounded-lg border px-2.5 py-1.5 font-medium ${
                hudLocked
                  ? "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-500"
                  : "border-amber-400 bg-amber-500/20 text-amber-200"
              }`}
              title="解锁后可拖动悬浮窗到任意位置，锁定后鼠标可穿透操作游戏"
            >
              {hudLocked ? <Lock className="h-3.5 w-3.5" /> : <Unlock className="h-3.5 w-3.5" />}
              {hudLocked ? "拖动定位" : "锁定穿透"}
            </button>
          )}

          <button
            onClick={handleHoverScan}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3 py-1.5 font-semibold text-zinc-950 hover:bg-amber-400"
          >
            <ScanSearch className="h-3.5 w-3.5" /> 悬停识别 (F9)
          </button>
        </div>
      </header>

      {/* Alerts */}
      {(busyMsg || errorMsg) && (
        <div
          className={`flex items-center justify-between px-5 py-2 text-xs ${
            errorMsg
              ? "border-b border-rose-500/40 bg-rose-950/50 text-rose-200"
              : "border-b border-amber-500/30 bg-amber-950/40 text-amber-200"
          }`}
        >
          <span>{errorMsg || busyMsg}</span>
          {errorMsg && (
            <button onClick={refreshAll} className="underline">
              重试连接
            </button>
          )}
        </div>
      )}

      {/* Main Split Body */}
      <div className="flex min-h-0 flex-1">
        {/* Left Sidebar: Import & Saved Builds */}
        <aside className="flex w-80 shrink-0 flex-col border-r border-zinc-800/90 bg-zinc-950/60 p-4">
          <div className="text-xs font-semibold uppercase tracking-wider text-zinc-400">
            导入暗黑核 BD 链接
          </div>
          <div className="mt-2 flex gap-1.5">
            <input
              value={urlInput}
              onChange={(e) => setUrlInput(e.target.value)}
              placeholder="粘贴 d2core.com/d4/planner?bd=..."
              className="min-w-0 flex-1 rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1.5 text-xs text-zinc-100 placeholder-zinc-500 focus:border-amber-500 focus:outline-none"
            />
            <button
              onClick={handleImport}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg bg-amber-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-amber-400"
            >
              <Download className="h-3.5 w-3.5" /> 导入
            </button>
          </div>

          <div className="mt-4 flex items-center justify-between text-xs text-zinc-400">
            <span>本地词典: {health?.gamedata.affixes ?? 0} 条词缀</span>
            <button
              onClick={async () => {
                setBusyMsg("正在同步暗黑核最新简中词典...");
                try {
                  await api.syncGameData(currentBuild?.data_channel || "ptr");
                  await refreshAll();
                } catch (e) {
                  setErrorMsg((e as Error).message);
                } finally {
                  setBusyMsg(null);
                }
              }}
              className="inline-flex items-center gap-1 text-amber-400 hover:text-amber-300"
            >
              <RefreshCw className="h-3 w-3" /> 更新词典
            </button>
          </div>

          <div className="mt-5 text-xs font-semibold uppercase tracking-wider text-zinc-400">
            已保存 BD ({builds.length})
          </div>
          <div className="mt-2 flex-1 space-y-2 overflow-y-auto pr-1">
            {builds.length === 0 ? (
              <div className="rounded-lg border border-dashed border-zinc-800 p-4 text-center text-xs text-zinc-500">
                点击上方「导入」即可解析示例 BD（25pV）
              </div>
            ) : (
              builds.map((b) => (
                <div
                  key={b.bd_id}
                  onClick={() => handleSelectBuild(b.bd_id, b.active_variant_index)}
                  className={`cursor-pointer rounded-lg border p-2.5 transition ${
                    b.is_active
                      ? "border-amber-500/60 bg-amber-500/10"
                      : "border-zinc-800 bg-zinc-900/50 hover:border-zinc-700"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="line-clamp-2 text-xs font-semibold text-zinc-100">
                      {b.title}
                    </div>
                    <button
                      onClick={(e) => {
                        e.stopPropagation();
                        handleDeleteBuild(b.bd_id);
                      }}
                      className="text-zinc-500 hover:text-rose-400"
                      title="删除"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                  <div className="mt-1.5 flex items-center gap-2 text-[11px] text-zinc-400">
                    <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-amber-300">
                      {b.char_class_zh}
                    </span>
                    <span>S{b.season}</span>
                    <span>{b.variant_count} 个变体</span>
                  </div>
                </div>
              ))
            )}
          </div>
        </aside>

        {/* Right Workspace */}
        <main className="flex min-w-0 flex-1 flex-col overflow-hidden">
          {currentBuild && (
            <div className="border-b border-zinc-800/90 bg-zinc-900/40 px-5 py-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="min-w-0">
                  <div className="truncate text-sm font-bold text-zinc-100">
                    {currentBuild.title}
                  </div>
                  <div className="mt-0.5 text-xs text-zinc-400">
                    职业: {currentBuild.char_class_zh} · 作者: {currentBuild.owner_nick || "未知"} ·
                    数据源: {currentBuild.data_channel.toUpperCase()}
                  </div>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-xs text-zinc-400">BD 变体:</span>
                  <select
                    value={currentBuild.active_variant_index}
                    onChange={(e) =>
                      handleSelectBuild(currentBuild.bd_id, Number(e.target.value))
                    }
                    className="max-w-xs rounded-lg border border-zinc-700 bg-zinc-900 px-2.5 py-1 text-xs text-amber-300 focus:border-amber-500 focus:outline-none"
                  >
                    {currentBuild.variants.map((v) => (
                      <option key={v.index} value={v.index}>
                        [var={v.index + 1}] {v.name}
                      </option>
                    ))}
                  </select>
                </div>
              </div>

              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  onClick={() => setActiveTab("gear")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    activeTab === "gear"
                      ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-500/50"
                      : "text-zinc-400 hover:bg-zinc-800"
                  }`}
                >
                  <Sparkles className="h-3.5 w-3.5" /> 目标装备蓝图 ({sortedGearSlots.length})
                </button>
                <button
                  onClick={() => setActiveTab("diagnosis")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    activeTab === "diagnosis"
                      ? "bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/50"
                      : "text-zinc-400 hover:bg-zinc-800"
                  }`}
                >
                  <BarChart3 className="h-3.5 w-3.5" /> 量化差距诊断
                </button>
                <button
                  onClick={() => setActiveTab("paragon")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    activeTab === "paragon"
                      ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-500/50"
                      : "text-zinc-400 hover:bg-zinc-800"
                  }`}
                >
                  <Layers className="h-3.5 w-3.5" /> 巅峰与技能领航 ({activeVariant?.paragon_total_points ?? 0}点)
                </button>
                <button
                  onClick={() => setActiveTab("vision")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    activeTab === "vision"
                      ? "bg-amber-500/20 text-amber-300 ring-1 ring-amber-500/50"
                      : "text-zinc-400 hover:bg-zinc-800"
                  }`}
                >
                  <ScanSearch className="h-3.5 w-3.5" /> 纯视觉 OCR & 悬浮窗测试台
                </button>
                <button
                  onClick={() => setActiveTab("knowledge")}
                  className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium ${
                    activeTab === "knowledge"
                      ? "bg-cyan-500/20 text-cyan-300 ring-1 ring-cyan-500/50"
                      : "text-zinc-400 hover:bg-zinc-800"
                  }`}
                >
                  <BookOpen className="h-3.5 w-3.5" /> 词条知识库 ({knowledge?.concept_count ?? 0})
                </button>
              </div>
            </div>
          )}

          {/* Tab Content */}
          <div className="flex-1 overflow-y-auto p-5">
            {activeTab === "gear" && activeVariant && (
              <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
                {sortedGearSlots.map((slot) => {
                  const tag = RARITY_TAG[slot.rarity] || RARITY_TAG.unknown;
                  return (
                    <div
                      key={slot.slot_id}
                      className={`rounded-xl border p-3.5 ${
                        RARITY_BORDER[slot.rarity] || RARITY_BORDER.unknown
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="rounded bg-zinc-900/90 px-2 py-0.5 text-[11px] font-semibold text-zinc-300">
                            {slot.slot_label}
                          </span>
                          <span className="text-sm font-bold text-zinc-100">
                            {slot.name || slot.item_type_label}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5">
                          {slot.is_core && (
                            <span className="rounded bg-rose-500/20 px-1.5 py-0.5 text-[10px] font-semibold text-rose-300">
                              核心
                            </span>
                          )}
                          <span className={`rounded px-1.5 py-0.5 text-[10px] ${tag.cls}`}>
                            {tag.label}
                          </span>
                        </div>
                      </div>

                      <div className="mt-2.5 space-y-1 text-xs">
                        {slot.mods.map((m, idx) => (
                          <div
                            key={idx}
                            className="flex items-center justify-between gap-2 rounded bg-zinc-950/60 px-2 py-1"
                          >
                            <span className="truncate text-zinc-200">
                              {m.is_greater && <span className="mr-1 text-rose-400">★太古</span>}
                              {m.category === "tempered" && (
                                <span className="mr-1 text-sky-400">[回火]</span>
                              )}
                              {m.category === "transfigured" && (
                                <span className="mr-1 text-violet-400">[嬗变]</span>
                              )}
                              {m.label_zh}
                            </span>
                            {m.crit_level > 0 && (
                              <span className="shrink-0 rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] text-amber-300">
                                精造 {m.crit_level}中
                              </span>
                            )}
                          </div>
                        ))}
                      </div>

                      {slot.sockets.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-1.5 text-[11px] text-zinc-400">
                          <span>镶孔:</span>
                          {slot.sockets.map((s, idx) => (
                            <span
                              key={idx}
                              className="rounded border border-zinc-700 bg-zinc-900 px-1.5 py-0.5 text-zinc-300"
                            >
                              {s.label_zh}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}

            {activeTab === "diagnosis" && currentBuild && (
              <Phase2Panel
                build={currentBuild}
                lastScanResult={scanResult}
                onRefreshHealth={() => api.health().then(setHealth).catch(() => {})}
              />
            )}

            {activeTab === "paragon" && currentBuild && (
              <Phase3ParagonPanel
                build={currentBuild}
                selectedBoardIndex={selectedParagonBoardIdx}
                onSelectBoardIndex={setSelectedParagonBoardIdx}
                onPushParagonToHud={pushParagonToHud}
                onParagonContextChange={handleParagonContextChange}
              />
            )}

            {activeTab === "vision" && (
              <div className="space-y-4">
                <div className="space-y-3 rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
                  <div className="flex flex-wrap items-center gap-3">
                    <label className="inline-flex cursor-pointer items-center gap-2 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 hover:bg-amber-400">
                      <Upload className="h-4 w-4" /> 上传装备截图测试
                      <input
                        type="file"
                        accept="image/png,image/jpeg,image/webp"
                        className="hidden"
                        onChange={(e) => {
                          const f = e.target.files?.[0];
                          if (f) handleUploadImage(f);
                          e.target.value = "";
                        }}
                      />
                    </label>
                    <select
                      value={manualSlot}
                      onChange={(e) => setManualSlot(e.target.value)}
                      className="rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-200"
                    >
                      <option value="">自动识别装备部位</option>
                      {sortedGearSlots.map((s) => (
                        <option key={s.slot_id} value={s.slot_id}>
                          强制对比槽位: {s.slot_label} ({s.name || s.item_type_label})
                        </option>
                      ))}
                    </select>
                    <label className="inline-flex cursor-pointer items-center gap-1.5 text-xs text-zinc-300">
                      <input
                        type="checkbox"
                        checked={hudFollowCursor}
                        onChange={(e) => setHudFollowCursor(e.target.checked)}
                        className="accent-amber-500"
                      />
                      <Move className="h-3.5 w-3.5 text-zinc-400" />
                      F9 扫描时悬浮窗跟随鼠标
                    </label>
                  </div>

                  {demoFixtures.length > 0 && (
                    <div className="border-t border-zinc-800 pt-3">
                      <div className="mb-2 text-[11px] font-semibold text-zinc-400">
                        一键用你的 3440×1440 实机截图测试（点击即实时识别并同步弹出悬浮窗）：
                      </div>
                      <div className="flex flex-wrap gap-2">
                        {demoFixtures.map((df) => (
                          <button
                            key={df.name}
                            onClick={() => handleRunDemoFixture(df.name)}
                            className="rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200 transition hover:border-amber-500/70 hover:text-amber-300"
                          >
                            {df.label}
                          </button>
                        ))}
                      </div>
                    </div>
                  )}
                </div>

                {scanResult && (
                  <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
                    <div className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
                      <div className="flex items-center justify-between border-b border-zinc-800 pb-3">
                        <div>
                          <div className="text-base font-bold text-amber-300">
                            {scanResult.scanned_item.raw_name || "未识别装备名"}
                          </div>
                          <div className="text-xs text-zinc-400">
                            槽位: {scanResult.slot_label || "未匹配"} · 目标:{" "}
                            {scanResult.target_item_name || "—"} · 耗时 {scanResult.elapsed_ms} ms
                          </div>
                        </div>
                        <div className="flex items-center gap-2">
                          <button
                            onClick={() => handleSaveScanToSnapshot(scanResult)}
                            disabled={!currentBuild}
                            className="inline-flex items-center gap-1 rounded-lg border border-emerald-500/60 bg-emerald-500/15 px-2.5 py-1.5 text-xs font-semibold text-emerald-200 transition hover:bg-emerald-500/25 disabled:opacity-40"
                            title="将此件装备评分录入 Phase 2 全身快照用于量化差距诊断"
                          >
                            <Save className="h-3.5 w-3.5" /> 存入全身快照
                          </button>
                          <div className="rounded-lg border border-amber-500/50 bg-amber-500/15 px-3 py-1.5 text-center">
                            <div className="text-xl font-black text-amber-300">
                              {scanResult.grade}
                            </div>
                            <div className="text-xs text-amber-200">{scanResult.score} 分</div>
                          </div>
                        </div>
                      </div>
                      {snapshotSaveToast && (
                        <div className="mt-2 rounded-lg border border-emerald-500/40 bg-emerald-950/40 px-2.5 py-1.5 text-xs text-emerald-200">
                          {snapshotSaveToast}
                        </div>
                      )}
                      <p className="mt-3 text-xs text-zinc-200">{scanResult.summary}</p>
                      <div className="mt-3 space-y-1.5 text-xs">
                        {scanResult.mod_results.map((m, idx) => (
                          <div
                            key={idx}
                            className="rounded bg-zinc-950/70 px-2.5 py-1.5"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span
                                className={
                                  m.status === "extra"
                                    ? "text-zinc-500"
                                    : m.status === "core_ga"
                                    ? "font-semibold text-amber-300"
                                    : m.status === "equiv_hit"
                                    ? "font-medium text-cyan-300"
                                    : m.status === "tempered_hit"
                                    ? "text-sky-300"
                                    : "text-emerald-300"
                                }
                              >
                                {m.status === "core_ga"
                                  ? "★ "
                                  : m.status === "equiv_hit"
                                  ? "≈ "
                                  : m.status === "extra"
                                  ? "× "
                                  : "✓ "}
                                {m.raw_text}
                              </span>
                              <span className="shrink-0 text-[11px] text-amber-300">{m.note}</span>
                            </div>
                            {m.equiv_reason && (
                              <div className="mt-0.5 text-[10px] text-cyan-300/80">
                                ↳ {m.equiv_reason}（目标: {m.target_label}）
                              </div>
                            )}
                          </div>
                        ))}
                      </div>
                      {scanResult.missing_mods.length > 0 && (
                        <div className="mt-3 border-t border-zinc-800 pt-2.5 text-xs">
                          <div className="font-semibold text-rose-400">缺失的目标词条：</div>
                          <ul className="mt-1 list-disc pl-4 text-zinc-400">
                            {scanResult.missing_mods.map((mm, i) => (
                              <li key={i}>{mm}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>

                    <div className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4 text-xs">
                      <div className="font-semibold text-zinc-300">OCR 原始识别调试信息</div>
                      <div className="mt-2 space-y-1 text-zinc-400">
                        <div>稀有度估计: {scanResult.scanned_item.rarity}</div>
                        <div>物品强度: {scanResult.scanned_item.item_power ?? "未检出"}</div>
                        <div>品质/精造: {scanResult.scanned_item.mw_level ?? "未检出"}</div>
                      </div>
                      <div className="mt-3 max-h-64 overflow-y-auto rounded-lg bg-zinc-950 p-3 font-mono text-[11px] text-zinc-300">
                        {scanResult.scanned_item.raw_lines.length > 0
                          ? scanResult.scanned_item.raw_lines.map((l, i) => (
                              <div key={i}>{l}</div>
                            ))
                          : "未识别到文本，请确认截图包含完整国服装备卡片。"}
                      </div>
                    </div>
                  </div>
                )}
              </div>
            )}

            {activeTab === "knowledge" && knowledge && (
              <div className="space-y-4">
                <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3">
                    <div className="text-[11px] text-zinc-400">核心规范概念 / 同义别名</div>
                    <div className="mt-1 text-lg font-bold text-cyan-300">
                      {knowledge.concept_count} / {knowledge.alias_count}
                    </div>
                  </div>
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3">
                    <div className="text-[11px] text-zinc-400">等效与上位覆盖规则</div>
                    <div className="mt-1 text-lg font-bold text-amber-300">
                      {knowledge.rule_count} 组
                    </div>
                  </div>
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3">
                    <div className="text-[11px] text-zinc-400">已同步暗黑核词缀库</div>
                    <div className="mt-1 text-lg font-bold text-emerald-300">
                      {knowledge.gamedata_affix_count} 条
                    </div>
                  </div>
                  <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-3">
                    <div className="text-[11px] text-zinc-400">当前 BD 推断主输出元素</div>
                    <div className="mt-1 text-lg font-bold text-purple-300">
                      {knowledge.active_build_elements.length > 0
                        ? knowledge.active_build_elements.join(" / ")
                        : "通用/未限定"}
                    </div>
                  </div>
                </div>

                {/* Interactive Equivalence Tester */}
                <div className="rounded-xl border border-cyan-500/30 bg-zinc-900/60 p-4">
                  <div className="text-xs font-semibold text-cyan-300">
                    在线验证词条等效判定（结合当前激活 BD 主元素与部位规则）
                  </div>
                  <div className="mt-2.5 flex flex-wrap items-center gap-2">
                    <input
                      value={eqScanInput}
                      onChange={(e) => setEqScanInput(e.target.value)}
                      placeholder="装备实际词条（如 x13% 全伤害增倍）"
                      className="min-w-44 flex-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
                    />
                    <span className="text-xs text-zinc-500">对比 BD 目标</span>
                    <input
                      value={eqTargetInput}
                      onChange={(e) => setEqTargetInput(e.target.value)}
                      placeholder="BD 目标词条（如 x10% 火焰伤害增倍）"
                      className="min-w-44 flex-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-100"
                    />
                    <select
                      value={eqSlotInput}
                      onChange={(e) => setEqSlotInput(e.target.value)}
                      className="rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200"
                    >
                      <option value="5">主手武器</option>
                      <option value="12">副手/法器</option>
                      <option value="2">手套</option>
                      <option value="8">护符</option>
                      <option value="9">戒指</option>
                      <option value="0">头盔</option>
                      <option value="1">胸甲</option>
                    </select>
                    <button
                      onClick={async () => {
                        const res = await api.testEquivalence(
                          eqScanInput,
                          eqTargetInput,
                          eqSlotInput
                        );
                        setEqTestRes(res);
                      }}
                      className="rounded-lg bg-cyan-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 hover:bg-cyan-400"
                    >
                      验证等效
                    </button>
                  </div>
                  {eqTestRes && (
                    <div
                      className={`mt-2.5 rounded-lg px-3 py-2 text-xs ${
                        eqTestRes.matched
                          ? "border border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
                          : "border border-rose-500/40 bg-rose-950/40 text-rose-200"
                      }`}
                    >
                      {eqTestRes.matched
                        ? `≈ 等效命中（权重 ${Math.round(eqTestRes.weight * 100)}%）：${
                            eqTestRes.reason_zh || "完全一致"
                          }`
                        : "× 不等效（无法替代目标词条）"}
                    </div>
                  )}
                </div>

                {/* Equivalence Rules List */}
                <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
                  <div className="text-xs font-semibold text-zinc-300">已内置等效与上位替代规则</div>
                  <div className="mt-2.5 space-y-2 text-xs">
                    {knowledge.rules.map((r) => (
                      <div
                        key={r.id}
                        className="rounded-lg border border-zinc-800/80 bg-zinc-950/60 p-2.5"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="font-medium text-zinc-100">
                            <span className="text-cyan-300">{r.from_labels.join(" / ")}</span>
                            <span className="mx-2 text-zinc-500">→</span>
                            <span className="text-amber-300">{r.to_labels.join(" / ")}</span>
                          </div>
                          <span className="rounded bg-zinc-800 px-2 py-0.5 text-[10px] text-zinc-300">
                            权重 {Math.round(r.weight * 100)}% · {r.slots}
                          </span>
                        </div>
                        <div className="mt-1 text-[11px] text-zinc-400">{r.reason_zh}</div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Searchable Concept Dictionary */}
                <div className="rounded-xl border border-zinc-800 bg-zinc-900/50 p-4">
                  <div className="flex items-center justify-between gap-3">
                    <div className="text-xs font-semibold text-zinc-300">
                      词条概念与同义别名表
                    </div>
                    <input
                      value={kbQuery}
                      onChange={(e) => setKbQuery(e.target.value)}
                      placeholder="搜索词条或别名（如 全伤害 / 法力 / 抗性）..."
                      className="w-64 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1 text-xs text-zinc-100"
                    />
                  </div>
                  <div className="mt-3 grid grid-cols-1 gap-2 md:grid-cols-2 lg:grid-cols-3">
                    {knowledge.concepts
                      .filter(
                        (c) =>
                          !kbQuery.trim() ||
                          c.name_zh.includes(kbQuery.trim()) ||
                          c.aliases.some((a) => a.includes(kbQuery.trim()))
                      )
                      .map((c) => (
                        <div
                          key={c.id}
                          className="rounded-lg border border-zinc-800 bg-zinc-950/60 p-2.5 text-xs"
                        >
                          <div className="flex items-center justify-between">
                            <span className="font-semibold text-zinc-100">{c.name_zh}</span>
                            <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-zinc-400">
                              {c.category}
                            </span>
                          </div>
                          <div className="mt-1 text-[11px] text-zinc-400">
                            别名: {c.aliases.join("、")}
                          </div>
                        </div>
                      ))}
                  </div>
                </div>
              </div>
            )}

            {!currentBuild && activeTab !== "vision" && activeTab !== "knowledge" && (
              <div className="flex h-full items-center justify-center text-sm text-zinc-500">
                请先在左侧粘贴暗黑核 BD 链接并点击「导入」。
              </div>
            )}
          </div>
        </main>
      </div>
    </div>
  );
}
