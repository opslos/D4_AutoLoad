import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Check,
  CheckSquare,
  ChevronLeft,
  ChevronRight,
  Compass,
  Eye,
  GitCompare,
  Layers,
  RotateCw,
  SlidersHorizontal,
  Sparkles,
  Square,
  Swords,
} from "lucide-react";
import { api } from "../api";
import type {
  BoardDiffItem,
  HudParagonData,
  ParagonBoardPlan,
  ParagonDiffResult,
  ParagonNodePlan,
  ParagonPlanResult,
  ParagonProgress,
  SkillPlanResult,
  UnifiedBuild,
} from "../types";

interface Phase3ParagonPanelProps {
  build: UnifiedBuild;
  selectedBoardIndex: number;
  onSelectBoardIndex: (idx: number) => void;
  onPushParagonToHud: (data: HudParagonData, openWindow?: boolean) => Promise<void>;
  onParagonContextChange?: (ctx: {
    plan: ParagonPlanResult;
    completedNodes: string[];
  }) => void;
}

const NODE_TYPE_LABEL: Record<string, string> = {
  start: "起始节点",
  gate: "盘面连接门",
  socket: "雕文插槽",
  legendary: "传奇节点",
  rare: "稀有节点",
  magic: "魔法节点",
  normal: "普通节点",
};

const DIFF_STATUS_BADGE: Record<
  BoardDiffItem["status"],
  { label: string; cls: string }
> = {
  unchanged: { label: "无变化", cls: "border-zinc-700 bg-zinc-800/70 text-zinc-400" },
  modified: { label: "节点调整", cls: "border-amber-500/50 bg-amber-500/15 text-amber-300" },
  rotated: { label: "旋转变动", cls: "border-cyan-500/50 bg-cyan-500/15 text-cyan-300" },
  added: { label: "新增盘面", cls: "border-emerald-500/50 bg-emerald-500/15 text-emerald-300" },
  removed: { label: "移除盘面", cls: "border-rose-500/50 bg-rose-500/15 text-rose-300" },
};

function nodeFill(node: ParagonNodePlan): string {
  switch (node.node_type) {
    case "start":
      return "#ffffff";
    case "gate":
      return "#22d3ee";
    case "socket":
      return "#0c4a6e";
    case "legendary":
      return "#f59e0b";
    case "rare":
      return "#eab308";
    case "magic":
      return "#60a5fa";
    default:
      return "#a1a1aa";
  }
}

function InteractiveParagonGrid({
  board,
  completedNodes,
  onToggleNode,
  onHoverNode,
}: {
  board: ParagonBoardPlan;
  completedNodes: Set<string>;
  onToggleNode: (node: ParagonNodePlan) => void;
  onHoverNode: (node: ParagonNodePlan | null) => void;
}) {
  const edges = useMemo(() => {
    const map = new Map<string, ParagonNodePlan>();
    for (const n of board.nodes) {
      if (n.included) {
        map.set(`${n.rot_row},${n.rot_col}`, n);
      }
    }
    const segs: Array<[number, number, number, number]> = [];
    for (const n of board.nodes) {
      if (!n.included) continue;
      const right = map.get(`${n.rot_row},${n.rot_col + 1}`);
      if (right) segs.push([n.rot_col, n.rot_row, right.rot_col, right.rot_row]);
      const down = map.get(`${n.rot_row + 1},${n.rot_col}`);
      if (down) segs.push([n.rot_col, n.rot_row, down.rot_col, down.rot_row]);
    }
    return segs;
  }, [board.nodes]);

  const cell = 18;
  const pad = 12;
  const size = pad * 2 + 21 * cell;
  const centerOf = (v: number) => pad + v * cell + cell / 2;

  return (
    <svg
      viewBox={`0 0 ${size} ${size}`}
      className="mx-auto h-auto w-full max-w-[404px] select-none rounded-xl border border-zinc-800 bg-zinc-950"
      onMouseLeave={() => onHoverNode(null)}
    >
      {/* 21x21 background grid */}
      {Array.from({ length: 21 }).map((_, idx) => {
        const pos = pad + idx * cell + cell / 2;
        const isCenter = idx === 10;
        return (
          <g key={idx}>
            <line
              x1={pad}
              y1={pos}
              x2={size - pad}
              y2={pos}
              stroke={isCenter ? "#27272a" : "#18181b"}
              strokeWidth={isCenter ? 1.1 : 0.7}
            />
            <line
              x1={pos}
              y1={pad}
              x2={pos}
              y2={size - pad}
              stroke={isCenter ? "#27272a" : "#18181b"}
              strokeWidth={isCenter ? 1.1 : 0.7}
            />
          </g>
        );
      })}

      {/* Coordinate edge ticks */}
      <text x={size / 2} y={9} textAnchor="middle" fill="#52525b" fontSize="8">
        上 (0,10)
      </text>
      <text x={size / 2} y={size - 3} textAnchor="middle" fill="#52525b" fontSize="8">
        下 (20,10)
      </text>

      {/* Connected path edges */}
      {edges.map(([c1, r1, c2, r2], idx) => (
        <line
          key={idx}
          x1={centerOf(c1)}
          y1={centerOf(r1)}
          x2={centerOf(c2)}
          y2={centerOf(r2)}
          stroke="#fbbf24"
          strokeOpacity="0.45"
          strokeWidth={2.2}
          strokeLinecap="round"
        />
      ))}

      {/* Nodes */}
      {board.nodes.map((node) => {
        const cx = centerOf(node.rot_col);
        const cy = centerOf(node.rot_row);
        const checked = completedNodes.has(node.id);

        if (!node.included) {
          return (
            <g
              key={node.id}
              onMouseEnter={() => onHoverNode(node)}
              className="cursor-default"
            >
              <circle
                cx={cx}
                cy={cy}
                r={5.2}
                fill="none"
                stroke="#52525b"
                strokeWidth={1.2}
                strokeDasharray="2.5 2"
              />
            </g>
          );
        }

        return (
          <g
            key={node.id}
            onMouseEnter={() => onHoverNode(node)}
            onClick={() => onToggleNode(node)}
            className="cursor-pointer"
          >
            {node.node_type === "socket" ? (
              <>
                <circle
                  cx={cx}
                  cy={cy}
                  r={7.8}
                  fill="#0c4a6e"
                  stroke={checked ? "#34d399" : "#38bdf8"}
                  strokeWidth={2.2}
                />
                <circle cx={cx} cy={cy} r={2.8} fill="#e0f2fe" />
              </>
            ) : node.node_type === "legendary" ? (
              <polygon
                points={`${cx},${cy - 7.8} ${cx + 7.8},${cy} ${cx},${cy + 7.8} ${cx - 7.8},${cy}`}
                fill="#f59e0b"
                stroke={checked ? "#34d399" : "#fef3c7"}
                strokeWidth={1.5}
              />
            ) : (
              <circle
                cx={cx}
                cy={cy}
                r={
                  node.node_type === "start" || node.node_type === "gate"
                    ? 6.8
                    : node.node_type === "rare"
                    ? 6.4
                    : node.node_type === "magic"
                    ? 5.6
                    : 4.8
                }
                fill={nodeFill(node)}
                stroke={checked ? "#34d399" : "#09090b"}
                strokeWidth={checked ? 2.2 : 1.2}
              />
            )}

            {/* Emerald checkmark overlay when checked */}
            {checked && (
              <path
                d={`M ${cx - 3.2} ${cy + 0.2} L ${cx - 0.8} ${cy + 2.7} L ${cx + 3.6} ${cy - 2.6}`}
                fill="none"
                stroke="#10b981"
                strokeWidth={2.1}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            )}
          </g>
        );
      })}
    </svg>
  );
}

export function Phase3ParagonPanel({
  build,
  selectedBoardIndex,
  onSelectBoardIndex,
  onPushParagonToHud,
  onParagonContextChange,
}: Phase3ParagonPanelProps) {
  const bdId = build.bd_id;
  const variantIdx = build.active_variant_index;

  const [plan, setPlan] = useState<ParagonPlanResult | null>(null);
  const [budget, setBudget] = useState<number | null>(null);
  const [sliderValue, setSliderValue] = useState<number>(250);
  const [progress, setProgress] = useState<ParagonProgress>({
    bd_id: bdId,
    variant_index: variantIdx,
    completed_boards: [],
    completed_nodes: [],
    updated_at: 0,
  });
  const [skills, setSkills] = useState<SkillPlanResult | null>(null);
  const [hoveredNode, setHoveredNode] = useState<ParagonNodePlan | null>(null);

  // Diff state
  const [fromVar, setFromVar] = useState<number>(variantIdx);
  const [toVar, setToVar] = useState<number>(
    build.variants.length > 1 ? (variantIdx + 1) % build.variants.length : variantIdx
  );
  const [diffResult, setDiffResult] = useState<ParagonDiffResult | null>(null);

  const [loadingPlan, setLoadingPlan] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [hudToast, setHudToast] = useState<string | null>(null);
  const debounceRef = useRef<number | null>(null);

  // Reset budget/diff defaults whenever build or variant changes
  useEffect(() => {
    setBudget(null);
    setFromVar(variantIdx);
    setToVar(
      build.variants.length > 1 ? (variantIdx + 1) % build.variants.length : variantIdx
    );
    setDiffResult(null);
  }, [bdId, variantIdx, build.variants.length]);

  const fetchPlan = useCallback(
    async (targetBudget: number | null) => {
      setLoadingPlan(true);
      try {
        const res = await api.getParagonPlan(
          bdId,
          variantIdx,
          targetBudget ?? undefined
        );
        setPlan(res);
        setSliderValue(res.budget_points);
        setErrorMsg(null);
      } catch (e) {
        setErrorMsg(`加载巅峰规划失败: ${(e as Error).message}`);
      } finally {
        setLoadingPlan(false);
      }
    },
    [bdId, variantIdx]
  );

  // Load plan, progress, skills
  useEffect(() => {
    fetchPlan(budget);
  }, [fetchPlan, budget]);

  useEffect(() => {
    Promise.all([
      api.getParagonProgress(bdId, variantIdx).catch(() => null),
      api.getSkillPlan(bdId, variantIdx).catch(() => null),
    ]).then(([prog, sk]) => {
      if (prog) setProgress(prog);
      if (sk) setSkills(sk);
    });
  }, [bdId, variantIdx]);

  // Notify Dashboard of latest paragon context (for F10 hotkey)
  useEffect(() => {
    if (plan) {
      onParagonContextChange?.({
        plan,
        completedNodes: progress.completed_nodes,
      });
    }
  }, [plan, progress.completed_nodes, onParagonContextChange]);

  // Load variant diff automatically when variants >= 2
  useEffect(() => {
    if (build.variants.length < 2) {
      setDiffResult(null);
      return;
    }
    api
      .getParagonDiff(bdId, fromVar, toVar)
      .then(setDiffResult)
      .catch(() => setDiffResult(null));
  }, [bdId, fromVar, toVar, build.variants.length]);

  const safeBoardIndex = useMemo(() => {
    if (!plan || plan.boards.length === 0) return 0;
    return Math.max(0, Math.min(selectedBoardIndex, plan.boards.length - 1));
  }, [plan, selectedBoardIndex]);

  const activeBoard = plan?.boards[safeBoardIndex] ?? null;
  const activeStep = plan?.steps[safeBoardIndex] ?? null;

  const completedBoardsSet = useMemo(
    () => new Set(progress.completed_boards),
    [progress.completed_boards]
  );
  const completedNodesSet = useMemo(
    () => new Set(progress.completed_nodes),
    [progress.completed_nodes]
  );

  const buildHudData = useCallback(
    (boardIdx: number): HudParagonData | null => {
      if (!plan || !plan.boards[boardIdx]) return null;
      const b = plan.boards[boardIdx];
      const step = plan.steps[boardIdx];
      return {
        board: b,
        board_index: boardIdx,
        total_boards: plan.boards.length,
        budget_points: plan.budget_points,
        allocated_points: plan.allocated_points,
        step_title: step?.title || `#${boardIdx + 1} ${b.board_name}`,
        completed_nodes: progress.completed_nodes,
      };
    },
    [plan, progress.completed_nodes]
  );

  const pushBoardIdx = useCallback(
    async (boardIdx: number, openWindow = true) => {
      onSelectBoardIndex(boardIdx);
      const hudData = buildHudData(boardIdx);
      if (!hudData) return;
      await onPushParagonToHud(hudData, openWindow);
      setHudToast(
        `已推送第 ${boardIdx + 1}/${hudData.total_boards} 盘「${hudData.board.board_name}」到纯视觉悬浮窗`
      );
      window.setTimeout(() => setHudToast(null), 2600);
    },
    [buildHudData, onPushParagonToHud, onSelectBoardIndex]
  );

  const handleSliderChange = (val: number) => {
    setSliderValue(val);
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    debounceRef.current = window.setTimeout(() => {
      setBudget(val);
    }, 120);
  };

  const handleBudgetPreset = (val: number | null) => {
    if (debounceRef.current) window.clearTimeout(debounceRef.current);
    setBudget(val);
    if (val !== null) setSliderValue(val);
    else if (plan) setSliderValue(plan.total_bd_points);
  };

  const persistProgress = async (nextBoards: number[], nextNodes: string[]) => {
    const optimistic: ParagonProgress = {
      ...progress,
      bd_id: bdId,
      variant_index: variantIdx,
      completed_boards: nextBoards,
      completed_nodes: nextNodes,
    };
    setProgress(optimistic);
    try {
      const saved = await api.saveParagonProgress({
        bd_id: bdId,
        variant_index: variantIdx,
        completed_boards: nextBoards,
        completed_nodes: nextNodes,
      });
      setProgress(saved);
    } catch (e) {
      setErrorMsg(`保存进度失败: ${(e as Error).message}`);
    }
  };

  const toggleBoardCompleted = (boardIdx: number) => {
    const set = new Set(progress.completed_boards);
    if (set.has(boardIdx)) set.delete(boardIdx);
    else set.add(boardIdx);
    persistProgress(Array.from(set).sort((a, b) => a - b), progress.completed_nodes);
  };

  const toggleNodeCompleted = (node: ParagonNodePlan) => {
    if (!node.included) return;
    const set = new Set(progress.completed_nodes);
    if (set.has(node.id)) set.delete(node.id);
    else set.add(node.id);
    persistProgress(progress.completed_boards, Array.from(set));
  };

  const totalBdPoints = plan?.total_bd_points ?? 250;
  const minBudget = Math.min(50, Math.max(10, totalBdPoints));
  const maxBudget = Math.max(50, totalBdPoints);

  return (
    <div className="space-y-4">
      {/* Alerts */}
      {(errorMsg || hudToast) && (
        <div
          className={`flex items-center justify-between rounded-xl border px-3.5 py-2 text-xs ${
            errorMsg
              ? "border-rose-500/40 bg-rose-950/40 text-rose-200"
              : "border-cyan-500/40 bg-cyan-950/40 text-cyan-200"
          }`}
        >
          <span>{errorMsg || hudToast}</span>
          <button
            onClick={() => {
              setErrorMsg(null);
              setHudToast(null);
            }}
            className="text-[11px] opacity-75 hover:opacity-100"
          >
            关闭
          </button>
        </div>
      )}

      {/* Top Point Budget Optimizer & Pure-Vision HUD Launch Bar */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <div className="flex items-center gap-2">
              <h2 className="flex items-center gap-1.5 text-base font-bold text-zinc-100">
                <Compass className="h-4 w-4 text-amber-400" /> 巅峰盘纯视觉领航 & 点数预算裁剪
              </h2>
              <span className="rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
                100% 纯视觉 · 零自动点击
              </span>
            </div>
            <p className="mt-1 text-xs text-zinc-400">
              点数不足时自动保连通性并优先保留雕文插槽与传奇节点；开启悬浮窗后在游戏中按{" "}
              <strong className="text-cyan-300">F10</strong> 自动切下一盘。
            </p>
          </div>

          <button
            onClick={() => pushBoardIdx(safeBoardIndex, true)}
            disabled={!activeBoard}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3.5 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-amber-400 disabled:opacity-50"
          >
            <Eye className="h-4 w-4" /> 一键开启巅峰纯视觉领航悬浮窗
          </button>
        </div>

        {/* Budget Slider + Quick Presets */}
        <div className="mt-4 rounded-xl border border-zinc-800 bg-zinc-950/70 p-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-2 text-xs">
              <SlidersHorizontal className="h-3.5 w-3.5 text-cyan-400" />
              <span className="font-semibold text-zinc-200">可用巅峰点数预算：</span>
              <input
                type="number"
                min={minBudget}
                max={maxBudget}
                value={sliderValue}
                onChange={(e) => {
                  const n = Math.max(
                    minBudget,
                    Math.min(maxBudget, Number(e.target.value) || minBudget)
                  );
                  handleSliderChange(n);
                }}
                className="w-20 rounded border border-zinc-700 bg-zinc-900 px-2 py-0.5 text-center text-xs font-bold text-amber-300 focus:border-amber-500 focus:outline-none"
              />
              <span className="text-zinc-500">/ {totalBdPoints} 点</span>
            </div>

            <div className="flex flex-wrap items-center gap-1.5 text-xs">
              {[150, 200, 247].map((preset) => {
                const disabled = preset > totalBdPoints;
                const active = budget === preset;
                return (
                  <button
                    key={preset}
                    disabled={disabled}
                    onClick={() => handleBudgetPreset(preset)}
                    className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition ${
                      active
                        ? "border-amber-400 bg-amber-500/20 text-amber-200"
                        : "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-500 disabled:opacity-35"
                    }`}
                  >
                    {preset}点
                  </button>
                );
              })}
              <button
                onClick={() => handleBudgetPreset(null)}
                className={`rounded-md border px-2.5 py-1 text-[11px] font-medium transition ${
                  budget === null || !plan?.is_pruned
                    ? "border-cyan-400 bg-cyan-500/20 text-cyan-200"
                    : "border-zinc-700 bg-zinc-900 text-zinc-300 hover:border-zinc-500"
                }`}
              >
                满点 ({totalBdPoints})
              </button>
            </div>
          </div>

          <div className="mt-2.5 flex items-center gap-3">
            <input
              type="range"
              min={minBudget}
              max={maxBudget}
              value={Math.min(maxBudget, Math.max(minBudget, sliderValue))}
              onChange={(e) => handleSliderChange(Number(e.target.value))}
              className="h-1.5 flex-1 cursor-pointer accent-amber-500"
            />
            <div className="flex shrink-0 items-center gap-2 text-xs">
              <span className="rounded bg-emerald-500/15 px-2 py-0.5 font-semibold text-emerald-300">
                已分配 {plan?.allocated_points ?? 0} 点
              </span>
              <span
                className={`rounded px-2 py-0.5 font-semibold ${
                  (plan?.pruned_points ?? 0) > 0
                    ? "bg-amber-500/15 text-amber-300"
                    : "bg-zinc-800 text-zinc-400"
                }`}
              >
                裁剪 {plan?.pruned_points ?? 0} 点
              </span>
              {loadingPlan && <span className="text-[11px] text-zinc-500">计算中...</span>}
            </div>
          </div>
        </div>
      </div>

      {/* Interactive 21x21 Grid + Board Step Navigator */}
      {plan && activeBoard && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
          {/* Left: Board List & Persistent Completion Checkboxes */}
          <div className="space-y-2.5 rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 xl:col-span-5">
            <div className="flex items-center justify-between">
              <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-amber-300">
                <Layers className="h-3.5 w-3.5" /> 巅峰盘步骤清单 ({plan.boards.length} 盘)
              </h3>
              <span className="text-[11px] text-zinc-400">
                已完成 {progress.completed_boards.length}/{plan.boards.length} 盘
              </span>
            </div>

            <div className="space-y-2">
              {plan.boards.map((b, idx) => {
                const isSelected = idx === safeBoardIndex;
                const isDone = completedBoardsSet.has(idx);
                const step = plan.steps[idx];
                return (
                  <div
                    key={`${b.board_id}-${idx}`}
                    onClick={() => pushBoardIdx(idx, false)}
                    className={`cursor-pointer rounded-xl border p-3 transition ${
                      isSelected
                        ? "border-amber-500/80 bg-amber-500/10"
                        : isDone
                        ? "border-emerald-500/35 bg-emerald-950/15 hover:border-emerald-500/60"
                        : "border-zinc-800 bg-zinc-950/60 hover:border-zinc-700"
                    }`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <div className="flex min-w-0 items-start gap-2">
                        <button
                          type="button"
                          onClick={(e) => {
                            e.stopPropagation();
                            toggleBoardCompleted(idx);
                          }}
                          className="mt-0.5 shrink-0 text-emerald-400 hover:text-emerald-300"
                          title={isDone ? "取消标记已完成" : "标记此盘已点完"}
                        >
                          {isDone ? (
                            <CheckSquare className="h-4 w-4" />
                          ) : (
                            <Square className="h-4 w-4 text-zinc-500" />
                          )}
                        </button>
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
                              #{idx + 1}
                            </span>
                            <span
                              className={`text-xs font-bold ${
                                isDone ? "text-emerald-300 line-through" : "text-zinc-100"
                              }`}
                            >
                              {b.board_name}
                            </span>
                          </div>
                          {step?.summary && (
                            <div className="mt-1 text-[11px] text-zinc-400">{step.summary}</div>
                          )}
                        </div>
                      </div>

                      <div className="shrink-0 text-right text-[11px]">
                        <div className="font-semibold text-zinc-200">
                          {b.allocated_points}
                          {b.pruned_points > 0 && (
                            <span className="text-zinc-500">/{b.total_points}</span>
                          )}
                          点
                        </div>
                        <div className="inline-flex items-center gap-0.5 text-[10px] text-cyan-300">
                          <RotateCw className="h-2.5 w-2.5" />
                          {b.rotate_deg}°
                        </div>
                      </div>
                    </div>

                    {b.glyph_name && (
                      <div className="mt-2 flex items-center justify-between border-t border-zinc-800/70 pt-1.5 text-[11px]">
                        <span className="rounded border border-sky-500/35 bg-sky-500/10 px-1.5 py-0.5 text-sky-300">
                          雕文: {b.glyph_name}
                          {b.glyph_rank > 0 ? ` (目标 Lv.${b.glyph_rank})` : ""}
                        </span>
                        <span className="text-[10px] text-zinc-500">点击即同步悬浮窗</span>
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </div>

          {/* Right: 21x21 Interactive Rotated Visual Grid */}
          <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 xl:col-span-7">
            <div className="flex flex-wrap items-center justify-between gap-2 border-b border-zinc-800 pb-3">
              <div>
                <div className="text-sm font-bold text-amber-300">
                  {activeStep?.title || `#${safeBoardIndex + 1} ${activeBoard.board_name}`}
                </div>
                <div className="mt-0.5 text-[11px] text-zinc-400">
                  已按游戏内视角完成 {activeBoard.rotate_deg}° 旋转 · 点击任意亮起节点可打勾记录进度
                </div>
              </div>

              <div className="flex items-center gap-1.5">
                <button
                  onClick={() =>
                    pushBoardIdx(
                      (safeBoardIndex - 1 + plan.boards.length) % plan.boards.length,
                      false
                    )
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200 hover:border-zinc-500"
                >
                  <ChevronLeft className="h-3.5 w-3.5" /> 上一盘
                </button>
                <button
                  onClick={() =>
                    pushBoardIdx((safeBoardIndex + 1) % plan.boards.length, false)
                  }
                  className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-1.5 text-xs text-zinc-200 hover:border-zinc-500"
                >
                  下一盘 <ChevronRight className="h-3.5 w-3.5" />
                </button>
                <button
                  onClick={() => pushBoardIdx(safeBoardIndex, true)}
                  className="inline-flex items-center gap-1 rounded-lg border border-cyan-500/60 bg-cyan-500/15 px-2.5 py-1.5 text-xs font-semibold text-cyan-200 hover:bg-cyan-500/25"
                >
                  <Eye className="h-3.5 w-3.5" /> 推送此盘到游戏悬浮窗
                </button>
              </div>
            </div>

            <div className="mt-3">
              <InteractiveParagonGrid
                board={activeBoard}
                completedNodes={completedNodesSet}
                onToggleNode={toggleNodeCompleted}
                onHoverNode={setHoveredNode}
              />
            </div>

            {/* Color Legend */}
            <div className="mt-3 flex flex-wrap items-center justify-center gap-x-3 gap-y-1 text-[11px] text-zinc-400">
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full bg-white" /> 起始
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full bg-cyan-400" /> 连接门
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full border-2 border-sky-400 bg-sky-900" />
                雕文槽
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rotate-45 bg-amber-500" /> 传奇
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full bg-yellow-500" /> 稀有
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full bg-blue-400" /> 魔法
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full bg-zinc-400" /> 普通
              </span>
              <span className="inline-flex items-center gap-1">
                <i className="inline-block h-2.5 w-2.5 rounded-full border border-dashed border-zinc-500" />
                预算裁剪
              </span>
              <span className="inline-flex items-center gap-1 text-emerald-300">
                <Check className="h-3 w-3" /> 已勾选
              </span>
            </div>

            {/* Node Inspector Footer */}
            <div className="mt-3 flex min-h-10 items-center justify-between rounded-lg border border-zinc-800 bg-zinc-950/80 px-3 py-2 text-xs">
              {hoveredNode ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[10px] text-amber-300">
                      {NODE_TYPE_LABEL[hoveredNode.node_type] || hoveredNode.node_type}
                    </span>
                    <span className="font-semibold text-zinc-100">{hoveredNode.label}</span>
                    <span className="text-zinc-500">
                      旋转后坐标 ({hoveredNode.rot_row}, {hoveredNode.rot_col})
                    </span>
                  </div>
                  <div className="shrink-0 text-[11px]">
                    {!hoveredNode.included ? (
                      <span className="text-zinc-500">当前预算已裁剪</span>
                    ) : completedNodesSet.has(hoveredNode.id) ? (
                      <span className="text-emerald-300">已点亮（点击取消）</span>
                    ) : (
                      <span className="text-cyan-300">
                        顺序 #{hoveredNode.step_order} · 点击标记已点
                      </span>
                    )}
                  </div>
                </>
              ) : (
                <span className="text-zinc-500">
                  鼠标悬停任意节点查看详情与坐标，点击亮起节点可持久化记录已点状态。
                </span>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Paragon Variant Diff Section */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-purple-300">
            <GitCompare className="h-3.5 w-3.5" /> 变体巅峰差异对比 (洗点最省路线)
          </h3>

          {build.variants.length >= 2 ? (
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="text-zinc-400">从变体</span>
              <select
                value={fromVar}
                onChange={(e) => setFromVar(Number(e.target.value))}
                className="max-w-52 rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-zinc-200"
              >
                {build.variants.map((v) => (
                  <option key={v.index} value={v.index}>
                    [var={v.index + 1}] {v.name}
                  </option>
                ))}
              </select>
              <span className="text-zinc-500">→ 切换到</span>
              <select
                value={toVar}
                onChange={(e) => setToVar(Number(e.target.value))}
                className="max-w-52 rounded-lg border border-zinc-700 bg-zinc-950 px-2 py-1 text-xs text-amber-300"
              >
                {build.variants.map((v) => (
                  <option key={v.index} value={v.index}>
                    [var={v.index + 1}] {v.name}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <span className="text-xs text-zinc-500">当前 BD 仅有 1 个变体，暂无跨变体差异</span>
          )}
        </div>

        {diffResult && (
          <div className="mt-3 space-y-3">
            <div className="flex flex-wrap items-center justify-between gap-2 rounded-lg border border-purple-500/30 bg-purple-950/20 px-3 py-2 text-xs">
              <span className="text-zinc-200">{diffResult.summary}</span>
              <div className="flex flex-wrap items-center gap-2">
                <span className="rounded bg-rose-500/20 px-2 py-0.5 font-semibold text-rose-300">
                  退还 {diffResult.nodes_to_refund_count} 点
                </span>
                <span className="rounded bg-emerald-500/20 px-2 py-0.5 font-semibold text-emerald-300">
                  新增 {diffResult.nodes_to_add_count} 点
                </span>
                <span className="rounded bg-zinc-800 px-2 py-0.5 text-zinc-300">
                  净变动 {diffResult.net_point_delta >= 0 ? "+" : ""}
                  {diffResult.net_point_delta} 点
                </span>
              </div>
            </div>

            <div className="grid grid-cols-1 gap-2 md:grid-cols-2">
              {diffResult.board_diffs.map((bd) => {
                const badge = DIFF_STATUS_BADGE[bd.status] || DIFF_STATUS_BADGE.unchanged;
                return (
                  <div
                    key={bd.board_id}
                    className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-3 text-xs"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="font-bold text-zinc-100">{bd.board_name}</span>
                      <span className={`rounded border px-1.5 py-0.5 text-[10px] ${badge.cls}`}>
                        {badge.label}
                      </span>
                    </div>
                    <div className="mt-1.5 flex flex-wrap items-center gap-2 text-[11px] text-zinc-400">
                      {bd.rotate_changed && (
                        <span className="text-cyan-300">
                          旋转: {bd.from_rotate_deg ?? 0}° → {bd.to_rotate_deg ?? 0}°
                        </span>
                      )}
                      {bd.glyph_changed && (
                        <span className="text-sky-300">
                          雕文: {bd.glyph_from || "无"} → {bd.glyph_to || "无"}
                        </span>
                      )}
                      {bd.nodes_to_refund_count > 0 && (
                        <span className="text-rose-300">退 -{bd.nodes_to_refund_count}</span>
                      )}
                      {bd.nodes_to_add_count > 0 && (
                        <span className="text-emerald-300">加 +{bd.nodes_to_add_count}</span>
                      )}
                      {bd.status === "unchanged" && <span>完全一致，无需改动</span>}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}
      </div>

      {/* Skill Bar & Rank Checklist */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-cyan-300">
            <Swords className="h-3.5 w-3.5" /> 技能栏与等级核对清单
          </h3>
          {skills && (
            <span className="text-[11px] text-zinc-400">
              {skills.char_class_zh} · {skills.skills.length} 个装备技能 · 累计{" "}
              <strong className="text-amber-300">{skills.total_skill_ranks}</strong> 级
            </span>
          )}
        </div>

        {skills && skills.skills.length > 0 ? (
          <div className="mt-3 grid grid-cols-1 gap-2.5 md:grid-cols-2 lg:grid-cols-3">
            {skills.skills.map((sk) => {
              const modsDisplay = sk.mods_zh.length > 0 ? sk.mods_zh : sk.mods;
              return (
                <div
                  key={`${sk.slot_order}-${sk.key}`}
                  className="rounded-xl border border-zinc-800 bg-zinc-950/75 p-3"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      <span className="flex h-6 w-6 items-center justify-center rounded-md bg-cyan-500/20 text-xs font-bold text-cyan-300">
                        {sk.slot_order}
                      </span>
                      <span className="text-sm font-bold text-zinc-100">{sk.name_zh}</span>
                    </div>
                    <span className="rounded border border-amber-500/40 bg-amber-500/15 px-2 py-0.5 text-xs font-bold text-amber-300">
                      Lv.{sk.rank}
                    </span>
                  </div>
                  {modsDisplay.length > 0 ? (
                    <div className="mt-2 flex flex-wrap gap-1">
                      {modsDisplay.map((m, i) => (
                        <span
                          key={i}
                          className="inline-flex items-center gap-0.5 rounded bg-zinc-900 px-1.5 py-0.5 text-[10px] text-zinc-300 ring-1 ring-zinc-800"
                        >
                          <Sparkles className="h-2.5 w-2.5 text-amber-400" />
                          {m}
                        </span>
                      ))}
                    </div>
                  ) : (
                    <div className="mt-2 text-[10px] text-zinc-500">技能标识: {sk.key}</div>
                  )}
                </div>
              );
            })}
          </div>
        ) : (
          <div className="mt-3 rounded-lg border border-dashed border-zinc-800 p-4 text-center text-xs text-zinc-500">
            {skills?.summary || "当前变体未配置技能栏数据。"}
          </div>
        )}
      </div>
    </div>
  );
}
