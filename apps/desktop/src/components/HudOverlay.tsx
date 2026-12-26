import { useEffect, useMemo, useState } from "react";
import { listen } from "@tauri-apps/api/event";
import type {
  CompareResult,
  HudParagonData,
  HudPayload,
  ParagonNodePlan,
} from "../types";

const GRADE_STYLE: Record<string, string> = {
  S: "bg-amber-500/25 text-amber-300 border-amber-400/70",
  A: "bg-emerald-500/25 text-emerald-300 border-emerald-400/70",
  B: "bg-sky-500/25 text-sky-300 border-sky-400/70",
  C: "bg-zinc-500/25 text-zinc-300 border-zinc-400/60",
  D: "bg-rose-500/25 text-rose-300 border-rose-400/70",
};

const RARITY_COLOR: Record<string, string> = {
  mythic: "text-purple-300",
  unique: "text-amber-300",
  legendary: "text-orange-300",
  rare: "text-yellow-300",
  unknown: "text-zinc-200",
};

interface HudModeState {
  draggable: boolean;
}

function normalizeHudPayload(raw: unknown): HudPayload | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  if (obj.mode === "paragon" && obj.data && typeof obj.data === "object") {
    return { mode: "paragon", data: obj.data as HudParagonData };
  }
  if (obj.mode === "gear" && obj.data && typeof obj.data === "object") {
    return { mode: "gear", data: obj.data as CompareResult };
  }
  // Backwards-compatible bare CompareResult
  if ("scanned_item" in obj && "score" in obj) {
    return { mode: "gear", data: raw as CompareResult };
  }
  return null;
}

function nodeFillColor(node: ParagonNodePlan): string {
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

function ParagonHudMinimap({ data }: { data: HudParagonData }) {
  const { board, board_index, total_boards, budget_points, allocated_points } = data;
  const completedSet = useMemo(
    () => new Set(data.completed_nodes ?? []),
    [data.completed_nodes]
  );

  // Build 4-neighbor path edges between included nodes
  const edges = useMemo(() => {
    const map = new Map<string, ParagonNodePlan>();
    for (const n of board.nodes) {
      if (n.included) {
        map.set(`${n.rot_row},${n.rot_col}`, n);
      }
    }
    const list: Array<[number, number, number, number]> = [];
    for (const n of board.nodes) {
      if (!n.included) continue;
      const right = map.get(`${n.rot_row},${n.rot_col + 1}`);
      if (right) {
        list.push([n.rot_col, n.rot_row, right.rot_col, right.rot_row]);
      }
      const down = map.get(`${n.rot_row + 1},${n.rot_col}`);
      if (down) {
        list.push([n.rot_col, n.rot_row, down.rot_col, down.rot_row]);
      }
    }
    return list;
  }, [board.nodes]);

  const cell = 11.5;
  const pad = 4;
  const size = pad * 2 + 21 * cell;
  const centerOf = (v: number) => pad + v * cell + cell / 2;

  const glyphLabel =
    board.glyph_name || (board.glyphs && board.glyphs[0]?.glyph_name) || "";
  const glyphRank =
    board.glyph_rank || (board.glyphs && board.glyphs[0]?.rank) || 0;

  return (
    <div className="p-2.5">
      {/* Compact Header */}
      <div className="flex items-start justify-between gap-2 border-b border-zinc-800 pb-1.5">
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <span className="rounded bg-amber-500/20 px-1.5 py-0.5 text-[10px] font-bold text-amber-300">
              {board_index + 1}/{total_boards}
            </span>
            <span className="truncate text-sm font-bold text-zinc-100">
              {board.board_name}
            </span>
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px]">
            <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-cyan-300">
              {board.rotate_deg === 0 ? "不旋转 (0°)" : `旋转 ${board.rotate_deg}°`}
            </span>
            {glyphLabel && (
              <span className="rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-300">
                雕文: {glyphLabel}
                {glyphRank > 0 ? ` Lv.${glyphRank}` : ""}
              </span>
            )}
          </div>
        </div>
        <div className="shrink-0 text-right text-[10px]">
          <div className="font-bold text-amber-300">本盘 {board.allocated_points} 点</div>
          <div className="text-zinc-400">
            总计 {allocated_points}/{budget_points}
          </div>
        </div>
      </div>

      {/* 21x21 Crisp SVG Rotated Minimap */}
      <div className="mt-2 flex items-center justify-center">
        <svg
          width={size}
          height={size}
          viewBox={`0 0 ${size} ${size}`}
          className="rounded-lg border border-zinc-800/90 bg-zinc-950/95"
        >
          {/* Subtle grid background */}
          {Array.from({ length: 21 }).map((_, idx) => {
            const pos = pad + idx * cell;
            const isMid = idx === 10;
            return (
              <g key={idx}>
                <line
                  x1={pad}
                  y1={pos + cell / 2}
                  x2={size - pad}
                  y2={pos + cell / 2}
                  stroke={isMid ? "#27272a" : "#18181b"}
                  strokeWidth={isMid ? 0.9 : 0.6}
                />
                <line
                  x1={pos + cell / 2}
                  y1={pad}
                  x2={pos + cell / 2}
                  y2={size - pad}
                  stroke={isMid ? "#27272a" : "#18181b"}
                  strokeWidth={isMid ? 0.9 : 0.6}
                />
              </g>
            );
          })}

          {/* Path connectors */}
          {edges.map(([c1, r1, c2, r2], idx) => (
            <line
              key={idx}
              x1={centerOf(c1)}
              y1={centerOf(r1)}
              x2={centerOf(c2)}
              y2={centerOf(r2)}
              stroke="#fbbf24"
              strokeOpacity="0.45"
              strokeWidth={1.6}
            />
          ))}

          {/* Nodes */}
          {board.nodes.map((n) => {
            const cx = centerOf(n.rot_col);
            const cy = centerOf(n.rot_row);
            const isChecked = completedSet.has(n.id);

            if (!n.included) {
              return (
                <circle
                  key={n.id}
                  cx={cx}
                  cy={cy}
                  r={3.2}
                  fill="none"
                  stroke="#52525b"
                  strokeWidth={1}
                  strokeDasharray="1.8 1.4"
                />
              );
            }

            if (n.node_type === "socket") {
              return (
                <g key={n.id}>
                  <circle
                    cx={cx}
                    cy={cy}
                    r={5.2}
                    fill="#0c4a6e"
                    stroke="#38bdf8"
                    strokeWidth={1.8}
                  />
                  <circle cx={cx} cy={cy} r={2.0} fill="#e0f2fe" />
                  {isChecked && (
                    <circle cx={cx} cy={cy} r={5.4} fill="none" stroke="#34d399" strokeWidth={1.5} />
                  )}
                </g>
              );
            }

            if (n.node_type === "legendary") {
              return (
                <g key={n.id}>
                  <polygon
                    points={`${cx},${cy - 5.2} ${cx + 5.2},${cy} ${cx},${cy + 5.2} ${cx - 5.2},${cy}`}
                    fill="#f59e0b"
                    stroke={isChecked ? "#34d399" : "#fef3c7"}
                    strokeWidth={1.2}
                  />
                </g>
              );
            }

            const r =
              n.node_type === "start" || n.node_type === "gate"
                ? 4.4
                : n.node_type === "rare"
                ? 4.2
                : n.node_type === "magic"
                ? 3.7
                : 3.1;

            return (
              <g key={n.id}>
                <circle
                  cx={cx}
                  cy={cy}
                  r={r}
                  fill={isChecked ? "#10b981" : nodeFillColor(n)}
                  stroke={isChecked ? "#a7f3d0" : "#09090b"}
                  strokeWidth={0.9}
                />
              </g>
            );
          })}
        </svg>
      </div>

      {/* Mini Legend */}
      <div className="mt-1.5 flex flex-wrap items-center justify-center gap-x-2.5 gap-y-0.5 text-[9px] text-zinc-400">
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rounded-full bg-white" /> 起点
        </span>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rounded-full bg-cyan-400" /> 门
        </span>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rounded-full border border-sky-400 bg-sky-900" /> 雕文
        </span>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rotate-45 bg-amber-500" /> 传奇
        </span>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rounded-full bg-yellow-500" /> 稀有
        </span>
        <span className="inline-flex items-center gap-1">
          <i className="inline-block h-2 w-2 rounded-full bg-blue-400" /> 魔法
        </span>
        {board.pruned_points > 0 && (
          <span className="inline-flex items-center gap-1 text-zinc-500">
            <i className="inline-block h-2 w-2 rounded-full border border-dashed border-zinc-500" />
            裁剪({board.pruned_points})
          </span>
        )}
      </div>

      {/* Footer */}
      <div className="mt-1.5 flex items-center justify-between border-t border-zinc-800/70 pt-1 text-[10px] text-zinc-400">
        <span className="truncate text-amber-300/90">纯视觉领航 · 零自动点击</span>
        <span className="shrink-0 font-medium text-zinc-300">F10 切换下一盘 · F8 显隐</span>
      </div>
    </div>
  );
}

export function HudOverlay() {
  const [payload, setPayload] = useState<HudPayload | null>(null);
  const [draggable, setDraggable] = useState(false);

  useEffect(() => {
    document.body.classList.add("hud-mode");
    const unlisteners: Array<() => void> = [];

    listen<unknown>("hud:update", (ev) => {
      const normalized = normalizeHudPayload(ev.payload);
      if (normalized) setPayload(normalized);
    }).then((fn) => unlisteners.push(fn));

    listen<HudModeState>("hud:mode", (ev) => {
      setDraggable(Boolean(ev.payload?.draggable));
    }).then((fn) => unlisteners.push(fn));

    return () => {
      document.body.classList.remove("hud-mode");
      unlisteners.forEach((fn) => fn());
    };
  }, []);

  const headerModeLabel =
    payload?.mode === "paragon"
      ? "巅峰视觉领航 HUD"
      : payload?.mode === "gear"
      ? "装备评分穿透 HUD"
      : "双模纯视觉穿透 HUD";

  return (
    <div className="p-2">
      <div
        className={`rounded-xl border bg-zinc-950/92 text-xs text-zinc-100 shadow-2xl ${
          draggable ? "border-amber-400/90 ring-2 ring-amber-400/30" : "border-zinc-700/80"
        }`}
      >
        {/* Optional Drag Handle (active when user unlocks HUD to reposition) */}
        <div
          data-tauri-drag-region
          className={`flex items-center justify-between rounded-t-xl border-b px-3 py-1 text-[10px] ${
            draggable
              ? "cursor-move border-amber-500/40 bg-amber-500/15 text-amber-200"
              : "border-zinc-800/80 bg-zinc-900/70 text-zinc-400"
          }`}
        >
          <span className="font-semibold tracking-wide">
            D4-AutoCraft · {draggable ? "按住此处拖动定位" : headerModeLabel}
          </span>
          <span>{draggable ? "未锁定" : "已锁定穿透"}</span>
        </div>

        {!payload ? (
          <div className="px-3.5 py-3">
            <div className="font-semibold text-amber-300">双模纯视觉悬浮窗已就绪</div>
            <div className="mt-1 leading-relaxed text-zinc-400">
              • 装备模式：悬停装备按 <span className="font-semibold text-amber-300">F9</span> 即刻打分
              <br />
              • 巅峰模式：按 <span className="font-semibold text-cyan-300">F10</span> 顺切下一块巅峰盘
              <br />
              • 按 <span className="font-semibold text-zinc-200">F8</span> 随时隐藏/显示悬浮窗
            </div>
          </div>
        ) : payload.mode === "paragon" ? (
          <ParagonHudMinimap data={payload.data} />
        ) : (
          (() => {
            const data = payload.data;
            return (
              <div className="p-3">
                {/* Header: Name + Grade */}
                <div className="flex items-start justify-between gap-2 border-b border-zinc-800 pb-2">
                  <div className="min-w-0">
                    <div
                      className={`truncate text-sm font-bold ${
                        RARITY_COLOR[data.scanned_item.rarity] || RARITY_COLOR.unknown
                      }`}
                    >
                      {data.scanned_item.raw_name || "未识别装备名"}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[10px] text-zinc-400">
                      <span>{data.slot_label || "未匹配槽位"}</span>
                      {data.scanned_item.item_power && (
                        <span>· {data.scanned_item.item_power} 强度</span>
                      )}
                      {data.scanned_item.mw_level && (
                        <span className="text-sky-300">· {data.scanned_item.mw_level}</span>
                      )}
                    </div>
                    <div className="mt-0.5 truncate text-[10px] text-zinc-400">
                      BD目标: <span className="text-zinc-200">{data.target_item_name || "—"}</span>
                    </div>
                  </div>
                  <div
                    className={`shrink-0 rounded-lg border px-2.5 py-1 text-center ${
                      GRADE_STYLE[data.grade] || GRADE_STYLE.C
                    }`}
                  >
                    <div className="text-base font-black leading-none">{data.grade}</div>
                    <div className="mt-0.5 text-[10px] font-semibold">{data.score}分</div>
                  </div>
                </div>

                {/* Score progress bar */}
                <div className="mt-2 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-amber-500 to-emerald-400 transition-all"
                    style={{ width: `${Math.max(4, Math.min(100, data.score))}%` }}
                  />
                </div>

                <div className="mt-2 text-[11px] text-zinc-300">{data.summary}</div>

                {/* Affix breakdown */}
                <div className="mt-2 space-y-1">
                  {data.mod_results.slice(0, 7).map((m, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between gap-2 rounded bg-zinc-900/90 px-2 py-1"
                    >
                      <span
                        className={`truncate ${
                          m.status === "extra"
                            ? "text-zinc-500"
                            : m.status === "core_ga"
                            ? "font-semibold text-amber-300"
                            : m.status === "equiv_hit"
                            ? "text-cyan-300"
                            : m.status === "tempered_hit"
                            ? "text-sky-300"
                            : "text-emerald-300"
                        }`}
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
                      {m.note && (
                        <span className="shrink-0 text-[10px] text-amber-300/90">{m.note}</span>
                      )}
                    </div>
                  ))}
                </div>

                {data.missing_mods.length > 0 && (
                  <div className="mt-2 border-t border-zinc-800 pt-1.5">
                    <div className="text-[10px] font-semibold text-rose-400">
                      缺失目标词条 ({data.missing_mods.length})：
                    </div>
                    <div className="mt-0.5 line-clamp-2 text-[10px] text-zinc-400">
                      {data.missing_mods.slice(0, 4).join(" / ")}
                    </div>
                  </div>
                )}

                <div className="mt-2 flex items-center justify-between border-t border-zinc-800/70 pt-1.5 text-[10px] text-zinc-500">
                  <span>耗时 {data.elapsed_ms} ms</span>
                  <span>F9 扫描 · F10 巅峰 · F8 显隐</span>
                </div>
              </div>
            );
          })()
        )}
      </div>
    </div>
  );
}
