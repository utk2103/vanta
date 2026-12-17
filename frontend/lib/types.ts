// Hand mirror of app/schemas/*.py. Field names identical (snake_case). Datetimes arrive as ISO strings.

export type Aspect = '1:1' | '4:5' | '9:16' | '16:9';
export type JobKind = 'compress' | 'reframe' | 'analyze' | 'quality' | 'capture' | 'fetch' | 'preset' | 'batch';
export type JobStatus = 'queued' | 'running' | 'succeeded' | 'failed' | 'cancelled';
export type JobOrigin = 'server' | 'cli';
export type OpName = 'compress' | 'reframe' | 'analyze';

export interface FsListing {
  path: string;
  parent: string | null;
  dirs: string[];
}

export interface DefaultOutput {
  path: string;
}

export interface JobOut {
  id: number;
  kind: JobKind;
  status: JobStatus;
  origin: JobOrigin;
  progress: number;
  params: Record<string, unknown>;
  input_media_id: number | null;
  output_media_id: number | null;
  output_dir: string | null;
  parent_id: number | null;
  result: Record<string, unknown> | null;
  error: string | null;
  ffmpeg_argv: string[] | null;
  stderr_tail: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}

export interface VideoStream {
  codec: string;
  width: number;
  height: number;
  fps: number;
  pix_fmt: string;
  rotation: number;
}

export interface AudioStream {
  codec: string;
  sample_rate: number;
  channels: number;
  bit_rate: number | null;
}

export interface ProbeResult {
  path: string;
  duration_s: number;
  size_bytes: number;
  format_name: string;
  bit_rate: number | null;
  video: VideoStream | null;
  audio: AudioStream | null;
}

export interface MediaOut {
  id: number;
  path: string;
  source: string;
  size_bytes: number;
  duration_s: number | null;
  width: number | null;
  height: number | null;
  created_at: string;
}

export interface RegisterPathRequest {
  path: string;
}

export interface FetchRequest {
  url: string;
  output_dir?: string | null;
}

export interface CompressParams {
  mode: 'target_size' | 'crf' | 'bitrate';
  max_mb: number | null;
  crf: number;
  video_kbps: number | null;
  codec: 'h264' | 'h265';
  preset: 'ultrafast' | 'veryfast' | 'fast' | 'medium' | 'slow' | 'slower';
  audio: 'copy' | 'aac' | 'none';
  audio_kbps: number;
}

export interface CompressResult {
  output: string;
  size_bytes: number;
  attempts: number;
  video_kbps: number | null;
  met_target: boolean;
  argv: string[];
}

export interface ReframeParams {
  aspect: Aspect;
  mode: 'smart' | 'center' | 'pad';
  scene_threshold: number;
  crf: number;
}

export interface ReframeResult {
  output: string;
  width: number;
  height: number;
  mode: 'smart' | 'center' | 'pad';
  cuts: number[];
  offsets: number[];
  faces_found: boolean;
}

export interface Segment {
  start: number;
  end: number;
}

export interface Loudness {
  integrated_lufs: number;
  lra: number;
  true_peak_dbtp: number;
}

export interface AnalysisResult {
  probe: ProbeResult;
  scenes: number[];
  bitrate_per_sec: number[];
  keyframe_times: number[];
  black: Segment[];
  freeze: Segment[];
  silence: Segment[];
  loudness: Loudness | null;
  contact_sheet: string;
}

export interface QualityResult {
  metric: 'vmaf' | 'ssim_psnr';
  vmaf: number | null;
  ssim: number | null;
  psnr: number | null;
}

export interface OpRequest {
  media_id: number;
  output_dir: string;
  params: Record<string, unknown>;
}

export interface QualityRequest {
  reference_media_id: number;
  media_id: number;
}

export interface BatchFilter {
  min_mb: number | null;
  max_mb: number | null;
  extensions: string[];
  source_aspect: Aspect | null;
  recursive: boolean;
}

export interface BatchRequest {
  root: string;
  filter: BatchFilter;
  op: OpName | 'preset';
  params: Record<string, unknown>;
  preset_id: number | null;
  output_dir: string;
}

export interface BatchSummary {
  total: number;
  succeeded: number;
  failed: number;
  skipped: number;
  failures: Record<string, unknown>[];
}

export interface CaptureParams {
  url: string;
  width: number;
  height: number;
  device_scale_factor: number;
  duration_s: number;
  fps: number;
  wait_for: string;
  scroll: 'none' | 'smooth';
  full_page_screenshot: boolean;
}

export interface CaptureResult {
  output: string;
  frames: number;
  duration_s: number;
  width: number;
  height: number;
  screenshot: string | null;
}

export interface CaptureRequest {
  params: CaptureParams;
  output_dir: string | null;
}

export interface PresetStep {
  op: OpName;
  params: Record<string, unknown>;
}

export interface PresetIn {
  name: string;
  steps: PresetStep[];
}

export interface PresetOut {
  id: number;
  name: string;
  steps: PresetStep[];
  created_at: string;
}

// /health shape is not a pydantic model in Task 0; only `status` and `capabilities` are contractual.
export interface Health {
  status: string;
  capabilities: Record<string, unknown>;
  [k: string]: unknown;
}
