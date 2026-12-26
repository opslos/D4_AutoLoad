export interface ModSpec {
  key: string;
  label_zh: string;
  value?: number | string | null;
  is_greater: boolean;
  crit_level: number;
  category: "native" | "tempered" | "transfigured" | "blood";
}

export interface SocketSpec {
  key: string;
  label_zh: string;
  type: string;
}

export interface GearSlotSpec {
  slot_id: string;
  slot_label: string;
  item_type: string;
  item_type_label: string;
  rarity: "mythic" | "unique" | "legendary" | "rare" | "unknown";
  key: string;
  name: string;
  aspect_name: string;
  is_core: boolean;
  is_mythic: boolean;
  item_power: number;
  quality: number;
  mods: ModSpec[];
  sockets: SocketSpec[];
}

export interface ParagonGlyphSpec {
  socket_node: string;
  glyph_key: string;
  glyph_name: string;
  rank: number;
}

export interface ParagonBoardSpec {
  board_id: string;
  board_name: string;
  index: number;
  parent?: string | null;
  rotate: number;
  x: number;
  y: number;
  node_count: number;
  glyphs: ParagonGlyphSpec[];
  nodes: string[];
}

export interface EquipSkillSpec {
  key: string;
  name_zh: string;
  rank: number;
  mods: string[];
}

export interface BuildVariantSpec {
  index: number;
  name: string;
  gear: Record<string, GearSlotSpec>;
  paragon_boards: ParagonBoardSpec[];
  paragon_total_points: number;
  equip_skills: EquipSkillSpec[];
}

export interface UnifiedBuild {
  source: string;
  bd_id: string;
  url: string;
  title: string;
  char_class: string;
  char_class_zh: string;
  season: number;
  data_channel: string;
  owner_nick: string;
  updated_at: number;
  active_variant_index: number;
  variants: BuildVariantSpec[];
}

export interface BuildSummary {
  bd_id: string;
  title: string;
  char_class: string;
  char_class_zh: string;
  season: number;
  owner_nick: string;
  variant_count: number;
  active_variant_index: number;
  is_active: boolean;
}

export interface ScannedMod {
  raw_text: string;
  normalized_text: string;
  matched_key?: string | null;
  matched_label?: string | null;
  value?: number | null;
  is_greater: boolean;
  is_tempered: boolean;
  mw_crits: number;
  match_confidence: number;
}

export interface ScannedItem {
  raw_name: string;
  item_type_text: string;
  slot_guess?: string | null;
  rarity: string;
  item_power?: number | null;
  mw_level?: string | null;
  mods: ScannedMod[];
  aspect_text: string;
  raw_lines: string[];
  elapsed_ms: number;
}

export interface ModCompareResult {
  raw_text: string;
  status: "core_ga" | "core_hit" | "equiv_hit" | "tempered_hit" | "transfigured_hit" | "extra";
  target_label?: string | null;
  is_greater: boolean;
  mw_crits: number;
  equiv_weight?: number;
  equiv_reason?: string;
  note: string;
}

export interface CompareResult {
  bd_id?: string | null;
  build_title: string;
  variant_index: number;
  variant_name: string;
  build_elements?: string[];
  slot_id?: string | null;
  slot_label: string;
  target_item_name: string;
  target_rarity: string;
  unique_matched?: boolean | null;
  score: number;
  grade: "S" | "A" | "B" | "C" | "D";
  matched_count: number;
  equiv_count?: number;
  target_count: number;
  ga_hits: number;
  mw_crit_hits: number;
  mod_results: ModCompareResult[];
  missing_mods: string[];
  summary: string;
  scanned_item: ScannedItem;
  cursor_x: number;
  cursor_y: number;
  elapsed_ms: number;
}

export interface KnowledgeConcept {
  id: string;
  name_zh: string;
  category: string;
  element: string;
  bucket: string;
  aliases: string[];
}

export interface KnowledgeRule {
  id: string;
  type: string;
  from_labels: string[];
  to_labels: string[];
  slots: string;
  weight: number;
  reason_zh: string;
}

export interface KnowledgeOverview {
  season_tag: string;
  concept_count: number;
  alias_count: number;
  rule_count: number;
  gamedata_affix_count: number;
  mapped_gamedata_count: number;
  active_build_elements: string[];
  concepts: KnowledgeConcept[];
  rules: KnowledgeRule[];
}

export interface HealthStatus {
  status: string;
  active_bd_id?: string | null;
  active_variant_index: number;
  gamedata: {
    loaded: boolean;
    channel?: string | null;
    affixes: number;
    uniques: number;
    legendaries: number;
    paragon_boards: number;
    paragon_glyphs: number;
    runes: number;
  };
  vision: {
    ocr_loaded: boolean;
    idle_seconds: number;
    idle_unload_threshold: number;
    intra_threads: number;
    rss_mb: number;
  };
}

// ============================================================================
// Phase 2: Full-Body Snapshot & 4-Dimensional Quantified Gap Diagnosis
// ============================================================================

export type GradeType = "S" | "A" | "B" | "C" | "D";

export interface CharacterStats {
  armor: number;
  all_res: number;
  crit_chance: number;
  attack_speed: number;
  cdr: number;
  life: number;
  main_stat: number;
  paragon_points: number;
  glyph_avg_rank: number;
}

export interface CharacterSnapshot {
  bd_id: string;
  variant_index: number;
  build_title: string;
  variant_name: string;
  slots: Record<string, CompareResult>;
  stats: CharacterStats;
  scanned_slot_count: number;
  total_slot_count: number;
  updated_at: number;
}

export interface DiagnosisDimensions {
  mechanics_score: number;
  breakpoint_score: number;
  gear_score: number;
  dps_ratio_pct: number;
}

export interface BreakpointCheck {
  key: string;
  label: string;
  current: number;
  target: number;
  unit: string;
  passed: boolean;
  ratio_pct: number;
  gap_text: string;
}

export interface SlotScoreEntry {
  slot_id: string;
  slot_label: string;
  target_name: string;
  target_rarity: string;
  is_core: boolean;
  scanned: boolean;
  equipped_name: string;
  score: number;
  grade: GradeType;
  weight: number;
  gap_impact: number;
  missing_mods: string[];
  advice: string;
}

export interface UpgradePriority {
  rank: number;
  slot_id: string;
  slot_label: string;
  current_score: number;
  expected_gain_pct: number;
  action_type: string;
  title: string;
  detail: string;
}

export interface DiagnosisReport {
  bd_id: string;
  variant_index: number;
  build_title: string;
  variant_name: string;
  overall_score: number;
  overall_grade: GradeType;
  scanned_slot_count: number;
  total_slot_count: number;
  dimensions: DiagnosisDimensions;
  breakpoints: BreakpointCheck[];
  dps_breakdown: Record<string, number>;
  slot_scores: SlotScoreEntry[];
  upgrade_priorities: UpgradePriority[];
  stats: CharacterStats;
}

export interface DemoFillResponse {
  status: string;
  filled_count: number;
  filled_slots: string[];
  skipped: { file: string; reason: string }[];
  snapshot: CharacterSnapshot;
  diagnosis: DiagnosisReport;
}

// ============================================================================
// Phase 3: Pure-Vision Paragon Board & Skill Tree Navigator
// ============================================================================

export type ParagonNodeType =
  | "start"
  | "gate"
  | "socket"
  | "legendary"
  | "rare"
  | "magic"
  | "normal";

export interface ParagonNodePlan {
  id: string;
  raw: string;
  row: number;
  col: number;
  rot_row: number;
  rot_col: number;
  node_key: string;
  node_type: ParagonNodeType;
  label: string;
  priority: number;
  included: boolean;
  step_order: number;
  glyph_name: string;
}

export interface ParagonBoardPlan {
  board_index: number;
  board_id: string;
  board_name: string;
  parent?: string | null;
  rotate: number;
  rotate_deg: number;
  x: number;
  y: number;
  total_points: number;
  allocated_points: number;
  pruned_points: number;
  glyph_name: string;
  glyph_rank: number;
  glyphs: ParagonGlyphSpec[];
  nodes: ParagonNodePlan[];
}

export interface ParagonStep {
  step_index: number;
  board_index: number;
  board_id: string;
  board_name: string;
  rotate: number;
  rotate_deg: number;
  node_count: number;
  total_board_nodes: number;
  pruned_count: number;
  glyph_name: string;
  glyph_rank: number;
  title: string;
  summary: string;
}

export interface ParagonPlanResult {
  bd_id: string;
  build_title: string;
  variant_index: number;
  variant_name: string;
  total_bd_points: number;
  budget_points: number;
  allocated_points: number;
  pruned_points: number;
  is_pruned: boolean;
  boards: ParagonBoardPlan[];
  steps: ParagonStep[];
}

export interface BoardDiffItem {
  board_id: string;
  board_name: string;
  status: "unchanged" | "modified" | "added" | "removed" | "rotated";
  from_index?: number | null;
  to_index?: number | null;
  from_rotate_deg?: number | null;
  to_rotate_deg?: number | null;
  rotate_changed: boolean;
  glyph_from: string;
  glyph_to: string;
  glyph_changed: boolean;
  nodes_to_refund: string[];
  nodes_to_add: string[];
  nodes_to_refund_count: number;
  nodes_to_add_count: number;
}

export interface ParagonDiffResult {
  bd_id: string;
  build_title: string;
  from_var: number;
  from_var_name: string;
  to_var: number;
  to_var_name: string;
  from_total_points: number;
  to_total_points: number;
  net_point_delta: number;
  boards_added: string[];
  boards_removed: string[];
  boards_rotated_changed: string[];
  nodes_to_refund_count: number;
  nodes_to_add_count: number;
  board_diffs: BoardDiffItem[];
  summary: string;
}

export interface SkillPlanItem {
  slot_order: number;
  key: string;
  name_zh: string;
  rank: number;
  mods: string[];
  mods_zh: string[];
}

export interface SkillPlanResult {
  bd_id: string;
  build_title: string;
  char_class: string;
  char_class_zh: string;
  variant_index: number;
  variant_name: string;
  total_skill_ranks: number;
  skills: SkillPlanItem[];
  summary: string;
}

export interface ParagonProgress {
  bd_id: string;
  variant_index: number;
  completed_boards: number[];
  completed_nodes: string[];
  updated_at: number;
}

// Dual-Mode Floating HUD Payload
export interface HudParagonData {
  board: ParagonBoardPlan;
  board_index: number;
  total_boards: number;
  budget_points: number;
  allocated_points: number;
  step_title: string;
  completed_nodes?: string[];
}

export type HudPayload =
  | { mode: "gear"; data: CompareResult }
  | { mode: "paragon"; data: HudParagonData };
