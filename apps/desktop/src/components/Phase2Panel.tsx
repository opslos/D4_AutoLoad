import { useCallback, useEffect, useMemo, useState } from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Flame,
  RefreshCw,
  Save,
  Sparkles,
  Target,
  Trash2,
  TrendingUp,
} from "lucide-react";
import { api } from "../api";
import type {
  CharacterStats,
  CompareResult,
  DiagnosisReport,
  UnifiedBuild,
} from "../types";

interface Phase2PanelProps {
  build: UnifiedBuild;
  lastScanResult: CompareResult | null;
  onRefreshHealth?: () => void;
}

const GRADE_BADGE: Record<string, string> = {
  S: "border-amber-400/70 bg-amber-500/20 text-amber-300",
  A: "border-emerald-400/70 bg-emerald-500/20 text-emerald-300",
  B: "border-sky-400/70 bg-sky-500/20 text-sky-300",
  C: "border-zinc-500/70 bg-zinc-700/30 text-zinc-300",
  D: "border-rose-500/70 bg-rose-500/20 text-rose-300",
};

const ACTION_BADGE: Record<string, { label: string; cls: string }> = {
  boss_farm: { label: "首领定向", cls: "border-purple-500/50 bg-purple-500/15 text-purple-300" },
  gamble: { label: "古币赌博", cls: "border-amber-500/50 bg-amber-500/15 text-amber-300" },
  enchant: { label: "秘术重洗", cls: "border-cyan-500/50 bg-cyan-500/15 text-cyan-300" },
  masterwork: { label: "铁匠精造", cls: "border-sky-500/50 bg-sky-500/15 text-sky-300" },
  breakpoint: { label: "阈值补齐", cls: "border-rose-500/50 bg-rose-500/15 text-rose-300" },
  paragon: { label: "巅峰雕文", cls: "border-emerald-500/50 bg-emerald-500/15 text-emerald-300" },
  scan: { label: "补扫录入", cls: "border-zinc-600 bg-zinc-800 text-zinc-300" },
};

const RARITY_TEXT: Record<string, string> = {
  mythic: "text-purple-300",
  unique: "text-amber-300",
  legendary: "text-orange-300",
  rare: "text-yellow-300",
  unknown: "text-zinc-300",
};

const STAT_FIELDS: Array<{
  key: keyof CharacterStats;
  label: string;
  unit: string;
  step: string;
}> = [
  { key: "armor", label: "护甲", unit: "", step: "10" },
  { key: "all_res", label: "全抗", unit: "%", step: "1" },
  { key: "crit_chance", label: "暴击", unit: "%", step: "1" },
  { key: "attack_speed", label: "攻速", unit: "%", step: "1" },
  { key: "cdr", label: "冷却", unit: "%", step: "1" },
  { key: "life", label: "生命", unit: "", step: "500" },
  { key: "main_stat", label: "主属性", unit: "", step: "50" },
  { key: "paragon_points", label: "巅峰点数", unit: "点", step: "1" },
  { key: "glyph_avg_rank", label: "雕文均级", unit: "级", step: "1" },
];

const DEFAULT_STATS: CharacterStats = {
  armor: 920,
  all_res: 64,
  crit_chance: 72,
  attack_speed: 34,
  cdr: 28,
  life: 13200,
  main_stat: 1850,
  paragon_points: 200,
  glyph_avg_rank: 40,
};

function FourAxisRadarSvg({
  mechanics,
  breakpoint,
  gear,
  dps,
}: {
  mechanics: number;
  breakpoint: number;
  gear: number;
  dps: number;
}) {
  const cx = 140;
  const cy = 126;
  const maxR = 84;

  const clamp01 = (v: number) => Math.max(0.04, Math.min(1, v / 100));
  const mR = clamp01(mechanics) * maxR;
  const bR = clamp01(breakpoint) * maxR;
  const gR = clamp01(gear) * maxR;
  const dR = clamp01(dps) * maxR;

  const points = [
    [cx, cy - mR], // Top: 机制完整度
    [cx + bR, cy], // Right: 阈值达标率
    [cx, cy + gR], // Bottom: 装备质量分
    [cx - dR, cy], // Left: 等效DPS达成率
  ];
  const polyStr = points.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(" ");

  const rings = [0.25, 0.5, 0.75, 1.0];

  return (
    <svg
      viewBox="0 0 280 252"
      className="mx-auto h-56 w-full max-w-[280px] select-none"
      role="img"
      aria-label="四维量化雷达图"
    >
      <defs>
        <linearGradient id="d4RadarFill" x1="0%" y1="0%" x2="100%" y2="100%">
          <stop offset="0%" stopColor="#f59e0b" stopOpacity="0.45" />
          <stop offset="100%" stopColor="#06b6d4" stopOpacity="0.32" />
        </linearGradient>
      </defs>

      {/* Concentric diamond rings */}
      {rings.map((ratio) => {
        const r = maxR * ratio;
        const d = `${cx},${cy - r} ${cx + r},${cy} ${cx},${cy + r} ${cx - r},${cy}`;
        return (
          <polygon
            key={ratio}
            points={d}
            fill="none"
            stroke={ratio === 1 ? "#3f3f46" : "#27272a"}
            strokeWidth={ratio === 1 ? 1.2 : 0.9}
            strokeDasharray={ratio === 1 ? undefined : "3 3"}
          />
        );
      })}

      {/* Axes */}
      <line x1={cx} y1={cy - maxR} x2={cx} y2={cy + maxR} stroke="#27272a" strokeWidth={1} />
      <line x1={cx - maxR} y1={cy} x2={cx + maxR} y2={cy} stroke="#27272a" strokeWidth={1} />

      {/* Ring percentage hints */}
      <text x={cx + 3} y={cy - maxR * 0.5 + 3} fill="#52525b" fontSize="8">
        50
      </text>
      <text x={cx + 3} y={cy - maxR + 9} fill="#71717a" fontSize="8">
        100
      </text>

      {/* Data Polygon */}
      <polygon
        points={polyStr}
        fill="url(#d4RadarFill)"
        stroke="#fbbf24"
        strokeWidth={2}
        strokeLinejoin="round"
      />

      {/* Vertices */}
      {points.map(([x, y], idx) => (
        <circle
          key={idx}
          cx={x}
          cy={y}
          r={3.5}
          fill={idx === 0 ? "#fbbf24" : idx === 1 ? "#34d399" : idx === 2 ? "#38bdf8" : "#c084fc"}
          stroke="#09090b"
          strokeWidth={1.2}
        />
      ))}

      {/* Axis Labels */}
      <text x={cx} y={16} textAnchor="middle" fill="#fcd34d" fontSize="11" fontWeight="700">
        机制完整度
      </text>
      <text x={cx} y={30} textAnchor="middle" fill="#a1a1aa" fontSize="10">
        {mechanics.toFixed(1)}%
      </text>

      <text x={cx + maxR + 8} y={cy - 3} textAnchor="start" fill="#6ee7b7" fontSize="10" fontWeight="700">
        阈值达标
      </text>
      <text x={cx + maxR + 8} y={cy + 11} textAnchor="start" fill="#a1a1aa" fontSize="10">
        {breakpoint.toFixed(1)}%
      </text>

      <text x={cx} y={cy + maxR + 18} textAnchor="middle" fill="#7dd3fc" fontSize="11" fontWeight="700">
        装备质量分
      </text>
      <text x={cx} y={cy + maxR + 31} textAnchor="middle" fill="#a1a1aa" fontSize="10">
        {gear.toFixed(1)}%
      </text>

      <text x={cx - maxR - 8} y={cy - 3} textAnchor="end" fill="#d8b4fe" fontSize="10" fontWeight="700">
        等效DPS
      </text>
      <text x={cx - maxR - 8} y={cy + 11} textAnchor="end" fill="#a1a1aa" fontSize="10">
        {dps.toFixed(1)}%
      </text>
    </svg>
  );
}

export function Phase2Panel({ build, lastScanResult, onRefreshHealth }: Phase2PanelProps) {
  const [report, setReport] = useState<DiagnosisReport | null>(null);
  const [statsForm, setStatsForm] = useState<CharacterStats>(DEFAULT_STATS);
  const [loading, setLoading] = useState(false);
  const [actionBusy, setActionBusy] = useState<string | null>(null);
  const [notice, setNotice] = useState<{ kind: "ok" | "err"; text: string } | null>(null);

  const bdId = build.bd_id;
  const variantIdx = build.active_variant_index;

  const loadDiagnosis = useCallback(async () => {
    setLoading(true);
    try {
      const diag = await api.getDiagnosis(bdId, variantIdx);
      setReport(diag);
      if (diag.stats) {
        setStatsForm(diag.stats);
      }
      setNotice(null);
    } catch (e) {
      setNotice({ kind: "err", text: `加载量化诊断失败: ${(e as Error).message}` });
    } finally {
      setLoading(false);
    }
  }, [bdId, variantIdx]);

  useEffect(() => {
    loadDiagnosis();
  }, [loadDiagnosis]);

  const handleDemoFill = async () => {
    setActionBusy("正在运行 6 件 3440×1440 实机截图 OCR 并填入全身快照...");
    setNotice(null);
    try {
      const res = await api.demoFillSnapshot(bdId, variantIdx);
      setReport(res.diagnosis);
      if (res.diagnosis?.stats) {
        setStatsForm(res.diagnosis.stats);
      }
      setNotice({
        kind: "ok",
        text: `已成功通过纯视觉 OCR 导入 ${res.filled_count} 件实机装备并更新四维诊断${
          res.skipped.length > 0 ? `（跳过 ${res.skipped.length} 件）` : ""
        }。`,
      });
      onRefreshHealth?.();
    } catch (e) {
      setNotice({ kind: "err", text: `一键导入失败: ${(e as Error).message}` });
    } finally {
      setActionBusy(null);
    }
  };

  const handleSaveLastScan = async () => {
    if (!lastScanResult) return;
    const slotId =
      lastScanResult.slot_id || lastScanResult.scanned_item.slot_guess || undefined;
    if (!slotId) {
      setNotice({ kind: "err", text: "最近一次扫描未识别到装备部位，无法写入全身快照。" });
      return;
    }
    setActionBusy("正在将最近扫描结果写入全身快照...");
    setNotice(null);
    try {
      await api.saveSnapshotSlot({
        bd_id: bdId,
        variant_index: variantIdx,
        slot_id: slotId,
        compare_result: lastScanResult,
      });
      await loadDiagnosis();
      setNotice({
        kind: "ok",
        text: `已将【${lastScanResult.scanned_item.raw_name || lastScanResult.slot_label}】存入【${
          lastScanResult.slot_label || slotId
        }】槽位并重算诊断。`,
      });
    } catch (e) {
      setNotice({ kind: "err", text: `存入快照失败: ${(e as Error).message}` });
    } finally {
      setActionBusy(null);
    }
  };

  const handleSaveStats = async () => {
    setActionBusy("正在保存角色面板并重算阈值与等效 DPS...");
    setNotice(null);
    try {
      await api.saveSnapshotStats({
        bd_id: bdId,
        variant_index: variantIdx,
        ...statsForm,
      });
      const diag = await api.getDiagnosis(bdId, variantIdx);
      setReport(diag);
      setStatsForm(diag.stats);
      setNotice({ kind: "ok", text: "角色面板参数已保存，四维量化雷达与阈值达标状态已实时更新。" });
    } catch (e) {
      setNotice({ kind: "err", text: `保存面板失败: ${(e as Error).message}` });
    } finally {
      setActionBusy(null);
    }
  };

  const handleDeleteSlot = async (slotId: string, slotLabel: string) => {
    setActionBusy(`正在移除【${slotLabel}】快照记录...`);
    try {
      await api.deleteSnapshotSlot(slotId, bdId, variantIdx);
      await loadDiagnosis();
      setNotice({ kind: "ok", text: `已清除【${slotLabel}】快照数据。` });
    } catch (e) {
      setNotice({ kind: "err", text: `移除失败: ${(e as Error).message}` });
    } finally {
      setActionBusy(null);
    }
  };

  const passedBreakpointsCount = useMemo(() => {
    if (!report) return 0;
    return report.breakpoints.filter((b) => b.passed).length;
  }, [report]);

  const gradeCls = report
    ? GRADE_BADGE[report.overall_grade] || GRADE_BADGE.C
    : GRADE_BADGE.D;

  return (
    <div className="space-y-4">
      {/* Status Banner */}
      {(actionBusy || notice) && (
        <div
          className={`flex items-center justify-between rounded-xl border px-3.5 py-2 text-xs ${
            actionBusy
              ? "border-amber-500/40 bg-amber-950/40 text-amber-200"
              : notice?.kind === "err"
              ? "border-rose-500/40 bg-rose-950/40 text-rose-200"
              : "border-emerald-500/40 bg-emerald-950/40 text-emerald-200"
          }`}
        >
          <span>{actionBusy || notice?.text}</span>
          {!actionBusy && notice && (
            <button
              onClick={() => setNotice(null)}
              className="text-[11px] opacity-75 hover:opacity-100"
            >
              关闭
            </button>
          )}
        </div>
      )}

      {/* Top Summary Row */}
      <div className="flex flex-wrap items-center justify-between gap-4 rounded-xl border border-zinc-800 bg-zinc-900/70 p-4">
        <div className="flex items-center gap-4">
          <div
            className={`flex h-16 w-16 shrink-0 flex-col items-center justify-center rounded-xl border ${gradeCls}`}
          >
            <span className="text-2xl font-black leading-none">
              {report?.overall_grade ?? "—"}
            </span>
            <span className="mt-1 text-[11px] font-semibold">
              {report ? `${report.overall_score} 分` : "计算中"}
            </span>
          </div>
          <div>
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-base font-bold text-zinc-100">全身构筑量化差距诊断</h2>
              <span className="rounded-full border border-cyan-500/40 bg-cyan-500/10 px-2 py-0.5 text-[11px] text-cyan-300">
                已录入部位 {report?.scanned_slot_count ?? 0} / {report?.total_slot_count ?? 0}
              </span>
              {report && (
                <span className="rounded-full border border-emerald-500/40 bg-emerald-500/10 px-2 py-0.5 text-[11px] text-emerald-300">
                  阈值达标 {passedBreakpointsCount} / {report.breakpoints.length}
                </span>
              )}
            </div>
            <p className="mt-1 text-xs text-zinc-400">
              基于暗黑核目标蓝图与实机 F9 扫描快照，从「机制完整度 · 阈值达标率 · 装备质量分 · 等效DPS」四维精准量化木桶短板。
            </p>
          </div>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={handleDemoFill}
            disabled={Boolean(actionBusy)}
            className="inline-flex items-center gap-1.5 rounded-lg bg-amber-500 px-3 py-2 text-xs font-semibold text-zinc-950 transition hover:bg-amber-400 disabled:opacity-50"
          >
            <Sparkles className="h-3.5 w-3.5" /> 一键导入6件实机装备演示
          </button>

          <button
            onClick={handleSaveLastScan}
            disabled={!lastScanResult || Boolean(actionBusy)}
            title={
              lastScanResult
                ? `存入最近识别的【${lastScanResult.scanned_item.raw_name || lastScanResult.slot_label}】`
                : "请先按 F9 扫描装备或上传一张装备截图"
            }
            className="inline-flex items-center gap-1.5 rounded-lg border border-cyan-500/60 bg-cyan-500/15 px-3 py-2 text-xs font-semibold text-cyan-200 transition hover:bg-cyan-500/25 disabled:cursor-not-allowed disabled:border-zinc-700 disabled:bg-zinc-900 disabled:text-zinc-500"
          >
            <Save className="h-3.5 w-3.5" /> 将最近 F9 扫描存入全身快照
          </button>

          <button
            onClick={loadDiagnosis}
            disabled={loading || Boolean(actionBusy)}
            className="inline-flex items-center gap-1 rounded-lg border border-zinc-700 bg-zinc-950 px-2.5 py-2 text-xs text-zinc-300 hover:border-zinc-500 disabled:opacity-50"
            title="刷新诊断"
          >
            <RefreshCw className={`h-3.5 w-3.5 ${loading ? "animate-spin" : ""}`} />
          </button>
        </div>
      </div>

      {/* Radar + Breakpoints Grid */}
      <div className="grid grid-cols-1 gap-4 xl:grid-cols-12">
        {/* 4-Axis Radar Card */}
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 xl:col-span-5">
          <div className="flex items-center justify-between">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-amber-300">
              <Target className="h-3.5 w-3.5" /> 四维量化雷达图
            </h3>
            <span className="text-[11px] text-zinc-500">权重 30% / 25% / 30% / 15%</span>
          </div>

          <div className="mt-2">
            <FourAxisRadarSvg
              mechanics={report?.dimensions.mechanics_score ?? 0}
              breakpoint={report?.dimensions.breakpoint_score ?? 0}
              gear={report?.dimensions.gear_score ?? 0}
              dps={report?.dimensions.dps_ratio_pct ?? 0}
            />
          </div>

          {/* 4 Dimension Mini Cards */}
          <div className="mt-2 grid grid-cols-2 gap-2 text-xs">
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-2.5">
              <div className="text-[11px] text-zinc-400">机制完整度 (30%)</div>
              <div className="mt-0.5 text-base font-bold text-amber-300">
                {report?.dimensions.mechanics_score.toFixed(1) ?? "0.0"}%
              </div>
              <div className="text-[10px] text-zinc-500">核心暗金 · 威能 · 符文镶孔</div>
            </div>
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-2.5">
              <div className="text-[11px] text-zinc-400">阈值达标率 (25%)</div>
              <div className="mt-0.5 text-base font-bold text-emerald-300">
                {report?.dimensions.breakpoint_score.toFixed(1) ?? "0.0"}%
              </div>
              <div className="text-[10px] text-zinc-500">护甲 · 全抗 · 暴击 · 雕文</div>
            </div>
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-2.5">
              <div className="text-[11px] text-zinc-400">装备质量分 (30%)</div>
              <div className="mt-0.5 text-base font-bold text-sky-300">
                {report?.dimensions.gear_score.toFixed(1) ?? "0.0"}%
              </div>
              <div className="text-[10px] text-zinc-500">部位加权平均得分</div>
            </div>
            <div className="rounded-lg border border-zinc-800 bg-zinc-950/70 p-2.5">
              <div className="text-[11px] text-zinc-400">等效 DPS 达成率 (15%)</div>
              <div className="mt-0.5 text-base font-bold text-purple-300">
                {report?.dimensions.dps_ratio_pct.toFixed(1) ?? "0.0"}%
              </div>
              <div className="text-[10px] text-zinc-500">D4 独立乘区透明估算</div>
            </div>
          </div>

          {report?.dps_breakdown && Object.keys(report.dps_breakdown).length > 0 && (
            <div className="mt-2.5 rounded-lg border border-purple-500/20 bg-purple-950/15 px-3 py-2 text-[11px] text-zinc-300">
              <span className="font-semibold text-purple-300">DPS 乘区拆解：</span>
              武器IP {Math.round((report.dps_breakdown.weapon_ip_factor ?? 0) * 100)}% × 主属性{" "}
              {Math.round((report.dps_breakdown.main_stat_factor ?? 0) * 100)}% × 暴击攻速{" "}
              {Math.round((report.dps_breakdown.crit_as_factor ?? 0) * 100)}% × 词条雕文{" "}
              {Math.round((report.dps_breakdown.matched_mult_factor ?? 0) * 100)}%
            </div>
          )}
        </div>

        {/* Editable Stats & Live Breakpoints Panel */}
        <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4 xl:col-span-7">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-emerald-300">
              <Flame className="h-3.5 w-3.5" /> 角色面板 & 关键阈值达标检测
            </h3>
            <button
              onClick={handleSaveStats}
              disabled={Boolean(actionBusy)}
              className="inline-flex items-center gap-1.5 rounded-lg bg-emerald-500 px-3 py-1.5 text-xs font-semibold text-zinc-950 transition hover:bg-emerald-400 disabled:opacity-50"
            >
              <Save className="h-3.5 w-3.5" /> 保存面板并重算
            </button>
          </div>

          {/* Inline Editable Character Stats */}
          <div className="mt-3 grid grid-cols-3 gap-2 sm:grid-cols-3">
            {STAT_FIELDS.map((f) => (
              <label
                key={f.key}
                className="flex flex-col rounded-lg border border-zinc-800 bg-zinc-950/70 px-2.5 py-1.5 text-[11px]"
              >
                <span className="text-zinc-400">
                  {f.label}
                  {f.unit ? ` (${f.unit})` : ""}
                </span>
                <input
                  type="number"
                  step={f.step}
                  value={statsForm[f.key]}
                  onChange={(e) => {
                    const num = Number(e.target.value);
                    setStatsForm((prev) => ({
                      ...prev,
                      [f.key]: Number.isFinite(num) ? num : 0,
                    }));
                  }}
                  className="mt-0.5 w-full bg-transparent text-sm font-semibold text-zinc-100 focus:text-amber-300 focus:outline-none"
                />
              </label>
            ))}
          </div>

          {/* Live Breakpoints Pass/Fail Grid */}
          <div className="mt-3.5 grid grid-cols-1 gap-2 sm:grid-cols-2">
            {(report?.breakpoints ?? []).map((bp) => (
              <div
                key={bp.key}
                className={`rounded-lg border px-3 py-2 text-xs ${
                  bp.passed
                    ? "border-emerald-500/35 bg-emerald-950/20"
                    : "border-rose-500/35 bg-rose-950/15"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-zinc-200">{bp.label}</span>
                  <span
                    className={`inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-[10px] font-semibold ${
                      bp.passed
                        ? "bg-emerald-500/20 text-emerald-300"
                        : "bg-rose-500/20 text-rose-300"
                    }`}
                  >
                    {bp.passed ? (
                      <CheckCircle2 className="h-3 w-3" />
                    ) : (
                      <AlertTriangle className="h-3 w-3" />
                    )}
                    {bp.gap_text}
                  </span>
                </div>
                <div className="mt-1 flex items-center justify-between text-[11px] text-zinc-400">
                  <span>
                    当前 <strong className="text-zinc-100">{bp.current}{bp.unit}</strong> / 目标{" "}
                    {bp.target}{bp.unit}
                  </span>
                  <span>{bp.ratio_pct}%</span>
                </div>
                <div className="mt-1.5 h-1.5 w-full overflow-hidden rounded-full bg-zinc-800">
                  <div
                    className={`h-full rounded-full ${
                      bp.passed ? "bg-emerald-400" : "bg-amber-400"
                    }`}
                    style={{ width: `${Math.max(4, Math.min(100, bp.ratio_pct))}%` }}
                  />
                </div>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Upgrade Priorities ROI Board */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
        <div className="flex items-center justify-between">
          <h3 className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wider text-amber-300">
            <TrendingUp className="h-3.5 w-3.5" /> 木桶短板 & 提升优先级 ROI 榜
          </h3>
          <span className="text-[11px] text-zinc-400">
            按预期综合收益降序排列 · 优先解决最高投入产出比短板
          </span>
        </div>

        {report && report.upgrade_priorities.length > 0 ? (
          <div className="mt-3 grid grid-cols-1 gap-2.5 lg:grid-cols-2">
            {report.upgrade_priorities.map((item) => {
              const tag = ACTION_BADGE[item.action_type] || ACTION_BADGE.scan;
              return (
                <div
                  key={`${item.rank}-${item.slot_id}`}
                  className="flex items-start justify-between gap-3 rounded-xl border border-zinc-800 bg-zinc-950/75 p-3"
                >
                  <div className="flex min-w-0 items-start gap-2.5">
                    <span
                      className={`flex h-6 w-6 shrink-0 items-center justify-center rounded-md text-xs font-black ${
                        item.rank === 1
                          ? "bg-amber-500 text-zinc-950"
                          : item.rank === 2
                          ? "bg-amber-500/30 text-amber-200"
                          : item.rank === 3
                          ? "bg-cyan-500/25 text-cyan-200"
                          : "bg-zinc-800 text-zinc-300"
                      }`}
                    >
                      {item.rank}
                    </span>
                    <div className="min-w-0">
                      <div className="flex flex-wrap items-center gap-1.5">
                        <span className={`rounded border px-1.5 py-0.5 text-[10px] ${tag.cls}`}>
                          {tag.label}
                        </span>
                        <span className="text-xs font-bold text-zinc-100">{item.title}</span>
                      </div>
                      <p className="mt-1 text-[11px] leading-relaxed text-zinc-400">
                        {item.detail}
                      </p>
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <div className="rounded-lg border border-emerald-500/40 bg-emerald-500/15 px-2 py-1 text-xs font-bold text-emerald-300">
                      +{item.expected_gain_pct}%
                    </div>
                    <div className="mt-1 text-[10px] text-zinc-500">
                      当前 {item.current_score}分
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        ) : (
          <div className="mt-3 rounded-lg border border-dashed border-zinc-800 p-4 text-center text-xs text-zinc-500">
            所有已录入部位与阈值均已接近毕业水准！
          </div>
        )}
      </div>

      {/* Full-Body Slot Comparison Table */}
      <div className="rounded-xl border border-zinc-800 bg-zinc-900/60 p-4">
        <div className="flex items-center justify-between">
          <h3 className="text-xs font-semibold uppercase tracking-wider text-cyan-300">
            全身各部位得分对比表 ({report?.slot_scores.length ?? 0} 个槽位)
          </h3>
          <span className="text-[11px] text-zinc-400">
            缺口影响越高代表该部位越拖后腿
          </span>
        </div>

        <div className="mt-3 overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b border-zinc-800 text-[11px] text-zinc-400">
                <th className="py-2 pr-3 font-medium">部位</th>
                <th className="py-2 pr-3 font-medium">BD 目标装备</th>
                <th className="py-2 pr-3 font-medium">当前已录入</th>
                <th className="py-2 pr-3 font-medium">评分</th>
                <th className="py-2 pr-3 font-medium">权重 / 缺口</th>
                <th className="py-2 pr-3 font-medium">短板建议</th>
                <th className="py-2 text-right font-medium">操作</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-zinc-800/70">
              {(report?.slot_scores ?? []).map((s) => (
                <tr key={s.slot_id} className="hover:bg-zinc-950/60">
                  <td className="whitespace-nowrap py-2.5 pr-3">
                    <div className="flex items-center gap-1.5">
                      <span className="rounded bg-zinc-800 px-1.5 py-0.5 text-[11px] font-semibold text-zinc-200">
                        {s.slot_label}
                      </span>
                      {s.is_core && (
                        <span className="rounded bg-rose-500/20 px-1 py-0.5 text-[10px] text-rose-300">
                          核心
                        </span>
                      )}
                    </div>
                  </td>
                  <td className="py-2.5 pr-3">
                    <div className={`font-medium ${RARITY_TEXT[s.target_rarity] || "text-zinc-200"}`}>
                      {s.target_name}
                    </div>
                  </td>
                  <td className="py-2.5 pr-3">
                    {s.scanned ? (
                      <span className="text-zinc-200">{s.equipped_name || "已扫描装备"}</span>
                    ) : (
                      <span className="text-zinc-500">未录入 (F9 扫描)</span>
                    )}
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-3">
                    <span
                      className={`inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-bold ${
                        GRADE_BADGE[s.grade] || GRADE_BADGE.D
                      }`}
                    >
                      {s.grade} · {s.score}
                    </span>
                  </td>
                  <td className="whitespace-nowrap py-2.5 pr-3 text-[11px] text-zinc-400">
                    <div>权重 {s.weight}</div>
                    <div className={s.gap_impact >= 8 ? "text-rose-400" : "text-zinc-500"}>
                      缺口 -{s.gap_impact}%
                    </div>
                  </td>
                  <td className="max-w-xs py-2.5 pr-3 text-[11px] text-zinc-300">
                    <div>{s.advice}</div>
                    {s.missing_mods.length > 0 && s.scanned && (
                      <div className="mt-0.5 truncate text-[10px] text-rose-400/90">
                        缺: {s.missing_mods.slice(0, 3).join(" / ")}
                      </div>
                    )}
                  </td>
                  <td className="py-2.5 text-right">
                    {s.scanned && (
                      <button
                        onClick={() => handleDeleteSlot(s.slot_id, s.slot_label)}
                        className="rounded p-1 text-zinc-500 hover:bg-zinc-800 hover:text-rose-400"
                        title="清除此部位快照"
                      >
                        <Trash2 className="h-3.5 w-3.5" />
                      </button>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
