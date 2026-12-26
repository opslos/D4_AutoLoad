import type {
  BuildSummary,
  CharacterSnapshot,
  CharacterStats,
  CompareResult,
  DemoFillResponse,
  DiagnosisReport,
  HealthStatus,
  KnowledgeOverview,
  ParagonDiffResult,
  ParagonPlanResult,
  ParagonProgress,
  SkillPlanResult,
  UnifiedBuild,
} from "./types";

const BASE_URL = "http://127.0.0.1:18420";

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE_URL}${path}`, init);
  if (!res.ok) {
    let msg = `HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data?.detail) msg = String(data.detail);
    } catch {
      // ignore
    }
    throw new Error(msg);
  }
  return (await res.json()) as T;
}

function buildQuery(params: Record<string, string | number | undefined | null>): string {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== null && v !== "") {
      qs.set(k, String(v));
    }
  }
  const str = qs.toString();
  return str ? `?${str}` : "";
}

export const api = {
  health: () => req<HealthStatus>("/api/health"),
  syncGameData: (channel: string) =>
    req<{ status: string; counts: Record<string, number> }>("/api/gamedata/sync", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ channel }),
    }),
  importBuild: (url: string) =>
    req<UnifiedBuild>("/api/builds/import", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ url }),
    }),
  listBuilds: () => req<BuildSummary[]>("/api/builds"),
  getBuild: (bdId: string) => req<UnifiedBuild>(`/api/builds/${encodeURIComponent(bdId)}`),
  setActiveBuild: (bdId: string, variantIndex: number) =>
    req<{ status: string }>("/api/builds/active", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ bd_id: bdId, variant_index: variantIndex }),
    }),
  deleteBuild: (bdId: string) =>
    req<{ status: string }>(`/api/builds/${encodeURIComponent(bdId)}`, {
      method: "DELETE",
    }),
  scanHover: (slotId?: string) =>
    req<CompareResult>(
      `/api/scan/hover${slotId ? `?slot_id=${encodeURIComponent(slotId)}` : ""}`,
      { method: "POST" }
    ),
  scanImage: async (file: File, slotId?: string): Promise<CompareResult> => {
    const form = new FormData();
    form.append("file", file);
    if (slotId) form.append("slot_id", slotId);
    return req<CompareResult>("/api/scan/image", {
      method: "POST",
      body: form,
    });
  },
  unloadOcr: () => req<{ released: boolean }>("/api/ocr/unload", { method: "POST" }),
  getKnowledge: () => req<KnowledgeOverview>("/api/knowledge"),
  testEquivalence: (scannedText: string, targetText: string, slotId: string) =>
    req<{
      matched: boolean;
      weight: number;
      match_type: string;
      reason_zh: string;
      rule_id: string;
      build_elements: string[];
    }>("/api/knowledge/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        scanned_text: scannedText,
        target_text: targetText,
        slot_id: slotId,
      }),
    }),
  listDemoFixtures: () => req<{ name: string; label: string }[]>("/api/demo/fixtures"),
  scanDemoFixture: (filename: string, slotId?: string) =>
    req<CompareResult>(
      `/api/demo/scan/${encodeURIComponent(filename)}${
        slotId ? `?slot_id=${encodeURIComponent(slotId)}` : ""
      }`,
      { method: "POST" }
    ),

  // Phase 2: Full-Body Snapshot & 4-Dim Quantified Diagnosis
  getSnapshot: (bdId?: string, variantIndex?: number) =>
    req<CharacterSnapshot>(
      `/api/phase2/snapshot${buildQuery({ bd_id: bdId, variant_index: variantIndex })}`
    ),
  saveSnapshotSlot: (payload: {
    bd_id?: string;
    variant_index?: number;
    slot_id?: string;
    compare_result: CompareResult;
  }) =>
    req<CharacterSnapshot>("/api/phase2/snapshot/slot", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  saveSnapshotStats: (
    payload: {
      bd_id?: string;
      variant_index?: number;
    } & Partial<CharacterStats>
  ) =>
    req<CharacterSnapshot>("/api/phase2/snapshot/stats", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
  deleteSnapshotSlot: (slotId: string, bdId?: string, variantIndex?: number) =>
    req<CharacterSnapshot>(
      `/api/phase2/snapshot/slot/${encodeURIComponent(slotId)}${buildQuery({
        bd_id: bdId,
        variant_index: variantIndex,
      })}`,
      { method: "DELETE" }
    ),
  demoFillSnapshot: (bdId?: string, variantIndex?: number) =>
    req<DemoFillResponse>(
      `/api/phase2/snapshot/demo-fill${buildQuery({
        bd_id: bdId,
        variant_index: variantIndex,
      })}`,
      { method: "POST" }
    ),
  getDiagnosis: (bdId?: string, variantIndex?: number) =>
    req<DiagnosisReport>(
      `/api/phase2/diagnosis${buildQuery({ bd_id: bdId, variant_index: variantIndex })}`
    ),

  // Phase 3: Pure-Vision Paragon Board & Skill Tree Navigator
  getParagonPlan: (bdId?: string, variantIndex?: number, budget?: number) =>
    req<ParagonPlanResult>(
      `/api/phase3/paragon/plan${buildQuery({
        bd_id: bdId,
        variant_index: variantIndex,
        budget,
      })}`
    ),
  getParagonDiff: (bdId: string | undefined, fromVar: number, toVar: number) =>
    req<ParagonDiffResult>(
      `/api/phase3/paragon/diff${buildQuery({
        bd_id: bdId,
        from_var: fromVar,
        to_var: toVar,
      })}`
    ),
  getSkillPlan: (bdId?: string, variantIndex?: number) =>
    req<SkillPlanResult>(
      `/api/phase3/skills/plan${buildQuery({
        bd_id: bdId,
        variant_index: variantIndex,
      })}`
    ),
  getParagonProgress: (bdId?: string, variantIndex?: number) =>
    req<ParagonProgress>(
      `/api/phase3/paragon/progress${buildQuery({
        bd_id: bdId,
        variant_index: variantIndex,
      })}`
    ),
  saveParagonProgress: (payload: {
    bd_id?: string;
    variant_index?: number;
    completed_boards: number[];
    completed_nodes: string[];
  }) =>
    req<ParagonProgress>("/api/phase3/paragon/progress", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    }),
};
