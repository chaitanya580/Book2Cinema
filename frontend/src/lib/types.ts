// Shapes returned by the Book2Cinema API (backend/app/api/serializers.py).

export type JobStatus = "PENDING" | "PROCESSING" | "COMPLETED" | "FAILED" | "CANCELLED";

export interface Profile {
  id: string;
  email: string;
  display_name: string | null;
  role: "user" | "admin";
  credits_balance: number;
  created_at: string;
}

export interface Job {
  id: string;
  job_type: string;
  stage: string;
  status: JobStatus;
  progress: number;
  message: string | null;
  error_message: string | null;
  retry_count: number;
  max_retries: number;
  book_id: string | null;
  movie_id: string | null;
  scene_id: string | null;
  parent_job_id: string | null;
  result: Record<string, unknown> | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  scene_number?: number | null;
  scene_title?: string | null;
}

export interface Book {
  id: string;
  title: string;
  author: string | null;
  original_filename: string;
  file_format: string;
  file_size: number;
  status: string;
  word_count: number | null;
  is_demo: boolean;
  error_message: string | null;
  rights_declaration: Record<string, string>;
  created_at: string;
  updated_at: string;
}

export interface ChapterInfo {
  index: number;
  title: string;
  word_count: number;
  summary: string | null;
  preview: string;
}

export type VisualStyle =
  | "cinematic_live_action"
  | "anime"
  | "3d_animation"
  | "illustrated_storybook"
  | "fantasy_cinema"
  | "realistic_drama";

export interface MovieSettings {
  visual_style: VisualStyle;
  adaptation_mode: "faithful" | "condensed" | "cinematic";
  language: string;
  aspect_ratio: "16:9" | "9:16" | "1:1" | "2.39:1" | "4:3";
  narration: "none" | "minimal" | "balanced" | "rich";
  dialogue: "book" | "adapted" | "none";
  subtitles: "burned" | "soft" | "off";
  preferred_ending: string;
  target_runtime_sec: number;
  narrator_voice?: string;
  customized?: boolean;
  production_run?: number;
}

export type MovieStatus =
  | "draft"
  | "screenplay"
  | "storyboard"
  | "ready"
  | "producing"
  | "rendering"
  | "completed"
  | "failed"
  | "cancelled";

export interface Render {
  id: string;
  status: string;
  duration_sec: number;
  width: number | null;
  height: number | null;
  size_bytes: number | null;
  sha256: string | null;
  includes_simulated: boolean;
  verified_at: string | null;
  video_url: string | null;
  download_url: string | null;
  subtitles_url: string | null;
  poster_url: string | null;
  thumbnail_url: string | null;
  probe: Record<string, unknown> | null;
  error_message: string | null;
}

export interface Movie {
  id: string;
  book_id: string;
  title: string;
  description: string | null;
  status: MovieStatus;
  settings: MovieSettings;
  estimated_cost_cents: number | null;
  actual_cost_cents: number | null;
  demo_mode: boolean;
  visibility: string;
  error_message: string | null;
  production_confirmed_at: string | null;
  created_at: string;
  updated_at: string;
  production_kind?: ProductionKind;
}

export interface ProductionKind {
  kind: "ai_completed" | "demo_completed" | "mixed_completed" | "partially_completed" | "failed" | "in_progress" | "draft";
  label: string;
  scenes_produced: number;
  scenes_total: number;
  story_ai?: boolean;
  real_assets?: number;
  demo_assets?: number;
}

export interface MovieListItem extends Movie {
  book: { id: string; title: string; status: string; error_message: string | null; is_demo: boolean } | null;
  active_job: Job | null;
  thumbnail_url: string | null;
}

export type StepState = "done" | "review" | "pending" | "active" | "failed";
export type StepKey = "upload" | "analysis" | "characters" | "customize" | "screenplay" | "storyboard" | "production";

export interface ProjectState extends Movie {
  book: Book | null;
  analysis: { id: string; status: string; is_simulated: boolean; provider: string } | null;
  characters: { total: number; approved: number; main_unapproved: string[] };
  screenplay: { id: string; status: string; version: number; scenes: number; runtime_sec: number } | null;
  storyboard: { total: number; generated: number; approved: number };
  render: Render | null;
  steps: Record<StepKey, StepState>;
  active_jobs: Job[];
  thumbnail_url: string | null;
}

export interface CharacterProfileData {
  name: string;
  importance: "main" | "supporting" | "minor";
  story_role: string;
  physical_appearance: string;
  age_appearance: string;
  facial_features: string;
  hairstyle: string;
  clothing: string;
  body_type: string;
  personality: string;
  voice_characteristics: string;
  motivation: string;
}

export interface StoryAnalysisData {
  title: string;
  author: string;
  genre: string;
  logline: string;
  plot_summary: string;
  setting: string;
  tone: string;
  themes: string[];
  chapter_summaries: { chapter_index: number; title: string; summary: string }[];
  characters: CharacterProfileData[];
  relationships: { character_a: string; character_b: string; relation: string }[];
  locations: { name: string; description: string; visual_details: string }[];
  timeline: { order: number; chapter_index: number; event: string; characters: string[]; importance: number }[];
  key_dialogue: { character: string; line: string }[];
  ending: string;
}

export interface Analysis {
  id: string;
  book_id: string;
  version: number;
  status: string;
  provider: string;
  is_simulated: boolean;
  data: StoryAnalysisData;
  approved_at: string | null;
  created_at: string;
}

export interface Asset {
  id: string;
  asset_type: string;
  url: string | null;
  mime_type: string | null;
  provider: string;
  model: string | null;
  is_simulated: boolean;
  duration_sec: number | null;
  created_at: string;
  references?: { character_references?: string[]; references_used?: number; references_prompt_only?: string[] };
}

export interface CharacterReference {
  id: string;
  is_primary: boolean;
  prompt: string | null;
  asset: Asset | null;
  style: string | null;
  created_at: string;
}

export interface Character {
  id: string;
  book_id: string;
  name: string;
  importance: "main" | "supporting" | "minor";
  story_role: string | null;
  physical_appearance: string | null;
  age_appearance: string | null;
  facial_features: string | null;
  hairstyle: string | null;
  clothing: string | null;
  body_type: string | null;
  personality: string | null;
  voice_characteristics: string | null;
  voice_id: string | null;
  relationships: unknown;
  approved: boolean;
  sort_order: number;
  references: CharacterReference[];
}

export interface DialogueLine {
  character: string;
  line: string;
  direction?: string;
}

export interface Continuity {
  status: "ok" | "warning";
  issues: string[];
  checked_by?: string;
  edited_by_user?: boolean;
}

export interface Scene {
  id: string;
  scene_number: number;
  title: string;
  location: string;
  time_of_day: string;
  characters: string[];
  description: string;
  camera_direction: string | null;
  visual_description: string | null;
  dialogue: DialogueLine[];
  narration: string | null;
  audio_instructions: string | null;
  duration_sec: number;
  source_chapters: number[];
  continuity: Continuity | null;
  status: string;
  regeneration_count: number;
}

export interface Screenplay {
  id: string;
  version: number;
  status: string;
  provider: string;
  is_simulated: boolean;
  logline: string | null;
  adaptation_notes: string | null;
  approved_at: string | null;
  runtime_sec: number;
  scenes: Scene[];
}

export interface Shot {
  shot_number: number;
  description: string;
  camera_angle: string;
  framing: string;
  camera_movement: string;
  characters: string[];
  duration_sec: number;
}

export interface Storyboard {
  id: string;
  version: number;
  status: string;
  shots: Shot[];
  lighting: string | null;
  composition: string | null;
  image: Asset | null;
  approved_at: string | null;
}

export interface StageStatus {
  provider: string;
  model: string | null;
  simulated: boolean;
  requires: string | null;
}

export interface ProvidersStatus {
  demo_mode: boolean;
  stages: Record<"story" | "image" | "video" | "voice" | "music" | "sfx", StageStatus>;
}

export interface SystemStatus {
  auth_mode: "local" | "supabase";
  storage_backend: string;
  ffmpeg: boolean;
  limits: { max_upload_mb: number; max_scenes: number; max_regenerations_per_scene: number };
  providers: ProvidersStatus;
}

export interface SceneEstimate {
  scene_id: string;
  scene_number: number;
  title: string;
  duration_sec: number;
  image_cents: number;
  video_cents: number;
  voice_cents: number;
  sfx_cents: number;
  total_cents: number;
}

export interface EstimateResponse {
  estimate: {
    total_cents: number;
    runtime_sec: number;
    music_cents: number;
    assembly_cents: number;
    simulated_stages: string[];
    scenes: SceneEstimate[];
  };
  confirm_token: string;
  balance_cents: number;
  blockers: string[];
  can_afford: boolean;
  providers: ProvidersStatus;
}

export interface ProductionStatus {
  movie: Movie;
  run: number;
  overall_progress: number;
  root: Job | null;
  jobs: Job[];
  cost: { estimated_cents: number | null; actual_cents: number; simulated_calls: number };
  render: Render | null;
  providers: ProvidersStatus;
}

export interface Theatre {
  movie: Movie;
  render: Render;
  book: { title: string | null; author: string | null };
  genre: string | null;
  logline: string | null;
  production: {
    analysis_provider: string | null;
    screenplay_provider: string | null;
    assets: Record<string, { count: number; simulated: number; providers: string[] }>;
    actual_cost_cents: number | null;
    scenes: number;
  };
}

export interface Voice {
  id: string;
  name: string;
  description: string;
}

export interface VoicesResponse {
  simulated: boolean;
  provider: string;
  default_narrator: string;
  voices: Voice[];
}

export interface UsageLine {
  provider: string;
  operation: string;
  calls: number;
  units: number;
  unit_type: string;
  cost_cents: number;
  simulated_calls: number;
  failed_calls: number;
}

export interface UsageResponse {
  scenes: { total: number; produced: number; storyboarded: number };
  api_usage: UsageLine[];
  api_calls: number;
  real_api_calls: number;
  assets: { asset_type: string; real: number; demo: number }[];
  cost: { estimated_cents: number | null; actual_cents: number };
  credits: { held: number; refunded: number; consumed: number; balance: number };
  failures: { failed_jobs: number; retries: number; recent: Job[] };
  active_jobs: number;
}

export interface ProviderCheck {
  ok: boolean | null;
  detail: string;
}
