export type ProjectStatus = "active" | "archived";

export interface Project {
  id: string;
  name: string;
  description: string | null;
  research_objective: string | null;
  research_questions: string[];
  status: ProjectStatus;
  owner_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ProjectListResponse {
  items: Project[];
  total: number;
}

export interface ProjectCreateInput {
  name: string;
  description?: string | null;
  research_objective?: string | null;
  research_questions?: string[];
}

export interface ProjectUpdateInput {
  name?: string;
  description?: string | null;
  research_objective?: string | null;
  research_questions?: string[];
  status?: ProjectStatus;
}

export interface HealthResponse {
  status: "ok" | "degraded";
  service: string;
  version: string;
  environment: string;
  database: "connected" | "error";
  timestamp: string;
}

export interface SystemStatusResponse {
  app_name: string;
  version: string;
  environment: string;
  data_dir: string;
  database_status: "connected" | "error";
  worker_queue: {
    queued: number;
    running: number;
    completed: number;
    failed: number;
  };
  ai_provider_status: string;
  pdf_pipeline_status: string;
  timestamp: string;
}

export interface InferenceCallSample {
  provider: string;
  model: string;
  operation: string;
  status: string;
  latency_ms: number;
  prompt_tokens: number;
  completion_tokens: number;
  tokens_per_second: number | null;
  load_duration_ms?: number | null;
  ttft_ms?: number | null;
  prompt_eval_ms?: number | null;
  eval_ms?: number | null;
  timestamp: string;
}

export interface OllamaRunnerProcess {
  name: string;
  size_mb: number;
  vram_mb: number;
  processor_mode: string;
}

export interface InferenceTelemetryResponse {
  ollama_url: string;
  ollama_model: string;
  ollama_embed_model: string;
  ollama_num_ctx: number;
  ollama_num_predict: number;
  ollama_keep_alive: string;
  ai_timeout_seconds: number;
  active_runners: OllamaRunnerProcess[];
  total_calls: number;
  error_count: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  avg_latency_ms: number;
  avg_tokens_per_second: number | null;
  avg_retrieval_ms?: number | null;
  avg_embedding_ms?: number | null;
  memory_available_mb?: number | null;
  swap_used_mb?: number | null;
  recent_calls: InferenceCallSample[];
}

export interface UserPreferences {
  default_provider: "ollama" | "hosted";
  default_model: string | null;
  default_search_mode: "lexical" | "hybrid";
  execute_agents_async: boolean;
  require_agent_approval: boolean;
}

export interface AuthUserSummary {
  id: string;
  display_name: string;
  email: string | null;
  preferences: UserPreferences;
}

export interface AuthSessionResponse {
  token: string;
  expires_at: string;
  user: AuthUserSummary;
}

export interface AuthStatusResponse {
  auth_required: boolean;
  authenticated: boolean;
  user: AuthUserSummary | null;
}

export type ExtractionStatus =
  | "uploaded"
  | "queued"
  | "extracting"
  | "indexing"
  | "ready"
  | "failed";

export type ReadingStatus = "unread" | "reading" | "read";

export interface ProcessingJob {
  id: string;
  project_id: string;
  document_id: string | null;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed";
  attempts: number;
  max_attempts: number;
  progress: number;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface DocumentItem {
  id: string;
  project_id: string;
  original_filename: string;
  mime_type: string;
  file_size: number;
  sha256: string;
  title: string | null;
  authors: string[];
  publication_year: number | null;
  page_count: number | null;
  extraction_status: ExtractionStatus;
  extraction_error: string | null;
  extraction_warnings: string[];
  reading_status: ReadingStatus;
  tags: string[];
  last_opened_at: string | null;
  created_at: string;
  updated_at: string;
  latest_job: ProcessingJob | null;
}

export interface DocumentListResponse {
  items: DocumentItem[];
  total: number;
}

export interface DocumentUpdateInput {
  title?: string | null;
  authors?: string[];
  publication_year?: number | null;
  reading_status?: ReadingStatus;
  tags?: string[];
}

export interface DocumentPageItem {
  id: string;
  document_id: string;
  page_index: number;
  page_number: number;
  extracted_text: string;
  extraction_status: "success" | "empty" | "failed";
  extraction_metadata: {
    image_count?: number;
    char_count?: number;
    warning?: string;
  } | null;
}

export interface DocumentPagesResponse {
  document_id: string;
  page_count: number;
  pages: DocumentPageItem[];
}

export type HighlightColor = "amber" | "blue" | "green" | "pink";

export interface HighlightItem {
  id: string;
  document_id: string;
  page_index: number;
  selected_text: string;
  start_offset: number | null;
  end_offset: number | null;
  color: HighlightColor;
  note: string | null;
  created_at: string;
}

export interface HighlightListResponse {
  items: HighlightItem[];
  total: number;
}

export interface NoteItem {
  id: string;
  project_id: string;
  document_id: string | null;
  page_index: number | null;
  title: string | null;
  content: string;
  created_at: string;
  updated_at: string;
}

export interface NoteListResponse {
  items: NoteItem[];
  total: number;
}

export interface DocumentSearchMatch {
  page_id: string;
  page_index: number;
  page_number: number;
  match_count: number;
  snippet: string;
  first_offset: number;
}

export interface DocumentSearchResponse {
  document_id: string;
  query: string;
  total_matches: number;
  matches: DocumentSearchMatch[];
}

export type SearchMode = "lexical" | "hybrid";
export type MatchSource = "lexical" | "semantic" | "hybrid";

export interface SearchSnippetPart {
  text: string;
  matched: boolean;
}

export interface ProjectSearchHit {
  chunk_id: string;
  document_id: string;
  document_title: string;
  original_filename: string;
  authors: string[];
  publication_year: number | null;
  page_id: string;
  page_index: number;
  page_number: number;
  snippet: string;
  snippet_parts: SearchSnippetPart[];
  score: number;
  match_type?: MatchSource;
}

export interface ProjectSearchResponse {
  project_id: string;
  query: string;
  mode?: SearchMode;
  total: number;
  limit: number;
  offset: number;
  items: ProjectSearchHit[];
}

export interface RebuildIndexResponse {
  project_id: string;
  indexed_chunks: number;
}

export interface ProviderHealth {
  provider: string;
  status: string;
  detail: string;
  default_model: string | null;
  available_models: string[];
}

export interface ProvidersStatusResponse {
  active_provider: string;
  providers: ProviderHealth[];
}

export type ScopeMode = "all_papers" | "selected_papers" | "single_paper";

export interface ConversationScope {
  mode: ScopeMode;
  document_ids: string[];
}

export interface CitationItem {
  id: string;
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_index: number;
  page_number: number;
  citation_label: string | null;
  quoted_excerpt: string;
}

export interface MessageStructuredData {
  status: "grounded" | "insufficient_evidence";
  direct_evidence: string[];
  interpretation: string | null;
  limitations: string | null;
}

export interface MessageItem {
  id: string;
  conversation_id: string;
  role: "user" | "assistant" | "system";
  content: string;
  structured: MessageStructuredData | null;
  provider: string | null;
  model: string | null;
  citations: CitationItem[];
  created_at: string;
}

export interface ConversationSummary {
  id: string;
  project_id: string;
  title: string;
  scope: ConversationScope;
  message_count: number;
  created_at: string;
  updated_at: string;
}

export interface ConversationListResponse {
  items: ConversationSummary[];
  total: number;
}

export interface ConversationDetail {
  id: string;
  project_id: string;
  title: string;
  scope: ConversationScope;
  messages: MessageItem[];
  created_at: string;
  updated_at: string;
}

export interface AskQuestionResponse {
  conversation_id: string;
  user_message: MessageItem;
  assistant_message: MessageItem;
}

export interface SummaryCitation {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page_index: number;
  page_number: number;
  citation_label: string;
  quoted_excerpt: string;
}

export interface PaperSummaryResponse {
  document_id: string;
  document_title: string;
  overview: string;
  key_findings: string[];
  methodology: string;
  limitations: string;
  citations: SummaryCitation[];
  provider: string;
  model: string;
  generated_at: string;
}

export interface AttentionJobItem {
  id: string;
  project_id: string;
  project_name: string;
  document_id: string | null;
  document_title: string | null;
  job_type: string;
  status: "queued" | "running" | "completed" | "failed";
  attempts: number;
  max_attempts: number;
  error_message: string | null;
  updated_at: string;
}

export interface AttentionJobListResponse {
  items: AttentionJobItem[];
  total: number;
}

export type AnalysisFieldKey =
  | "objective"
  | "methodology"
  | "adaptation_objective"
  | "parameters_updated"
  | "model"
  | "procedure"
  | "dataset"
  | "metrics"
  | "results"
  | "reported_benefits"
  | "limitations"
  | "failure_cases_and_assumptions"
  | "future_work";

export interface EvidenceReference {
  chunk_id: string;
  document_id: string;
  document_title: string;
  original_filename?: string;
  page_index: number;
  page_number: number;
  quoted_excerpt: string;
}

export interface StructuredFieldValue {
  field: AnalysisFieldKey;
  label: string;
  value: string | null;
  status: "identified" | "not_identified";
  citations: EvidenceReference[];
}

export interface PaperAnalysisResponse {
  id: string;
  project_id: string;
  document_id: string;
  document_title: string;
  is_provisional: boolean;
  provider: string;
  model: string;
  prompt_version: string;
  fields: StructuredFieldValue[];
  created_at: string;
  updated_at: string;
}

export interface ComparisonCell {
  document_id: string;
  document_title: string;
  value: string | null;
  status: "identified" | "not_identified";
  citations: EvidenceReference[];
}

export interface ComparisonDimensionRow {
  dimension: AnalysisFieldKey;
  label: string;
  cells: ComparisonCell[];
}

export interface PaperComparisonResponse {
  id: string;
  project_id: string;
  title: string;
  document_ids: string[];
  document_titles: string[];
  dimensions: ComparisonDimensionRow[];
  is_provisional: boolean;
  created_at: string;
}

export interface PaperComparisonListResponse {
  items: PaperComparisonResponse[];
  total: number;
}

export type CandidateKind = "gap" | "contradiction" | "research_question" | "hypothesis";
export type CandidateStatus = "candidate" | "accepted" | "rejected";

export interface ResearchCandidateItem {
  id: string;
  project_id: string;
  kind: CandidateKind;
  title: string;
  description: string;
  rationale: string | null;
  document_ids: string[];
  citations: EvidenceReference[];
  status: CandidateStatus;
  reviewer_note: string | null;
  is_provisional: boolean;
  provider: string;
  model: string;
  created_at: string;
  updated_at: string;
}

export interface ResearchCandidateListResponse {
  items: ResearchCandidateItem[];
  total: number;
}

export type DatasetFormat = "csv" | "tsv" | "json";
export type ExperimentStatus = "planned" | "running" | "completed" | "failed" | "cancelled";
export type RunStatus = "running" | "completed" | "failed" | "cancelled";
export type ArtifactKind = "weights" | "plot" | "predictions" | "log" | "other";
export type StatisticalTestType = "descriptive" | "welch_t" | "pearson_correlation";

export interface DatasetColumnProfile {
  name: string;
  inferred_type: "numeric" | "boolean" | "text" | "empty";
  non_null_count: number;
  missing_count: number;
  unique_count: number;
  mean: number | null;
  std: number | null;
  min: number | null;
  median: number | null;
  max: number | null;
  sample_values: string[];
}

export interface DatasetAssociatedExperiment {
  id: string;
  name: string;
  status: ExperimentStatus;
  run_count: number;
}

export interface DatasetItem {
  id: string;
  project_id: string;
  name: string;
  description: string | null;
  original_filename: string;
  file_format: DatasetFormat;
  file_size: number;
  row_count: number;
  column_count: number;
  source_url: string | null;
  license: string | null;
  schema_columns: DatasetColumnProfile[];
  associated_experiments: DatasetAssociatedExperiment[];
  created_at: string;
  updated_at: string;
}

export interface DatasetListResponse {
  items: DatasetItem[];
  total: number;
}

export interface DatasetRowsResponse {
  dataset_id: string;
  columns: string[];
  rows: Record<string, string | null>[];
  offset: number;
  limit: number;
  total_rows: number;
}

export interface ExperimentMetricItem {
  id: string;
  run_id: string;
  metric_name: string;
  metric_value: number;
  step: number | null;
  recorded_at: string;
}

export interface ExperimentArtifactItem {
  id: string;
  run_id: string;
  filename: string;
  mime_type: string;
  file_size: number;
  kind: ArtifactKind;
  created_at: string;
}

export interface ExperimentRunItem {
  id: string;
  experiment_id: string;
  run_number: number;
  execution_provider: string;
  is_externally_recorded: boolean;
  status: RunStatus;
  notes: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  metrics: ExperimentMetricItem[];
  artifacts: ExperimentArtifactItem[];
}

export interface ExperimentItem {
  id: string;
  project_id: string;
  dataset_id: string | null;
  dataset_name: string | null;
  name: string;
  hypothesis: string | null;
  objective: string | null;
  configuration: Record<string, unknown>;
  code_version: string | null;
  status: ExperimentStatus;
  has_executed_runs: boolean;
  run_count: number;
  latest_metrics: Record<string, number>;
  created_at: string;
  updated_at: string;
}

export interface ExperimentDetail extends ExperimentItem {
  runs: ExperimentRunItem[];
}

export interface ExperimentListResponse {
  items: ExperimentItem[];
  total: number;
}

export interface ResultsMetricSeriesPoint {
  experiment_id: string;
  experiment_name: string;
  dataset_id: string | null;
  dataset_name: string | null;
  run_id: string;
  run_number: number;
  run_status: RunStatus;
  metric_name: string;
  metric_value: number;
  step: number | null;
  recorded_at: string;
}

export interface ResultsSummaryResponse {
  project_id: string;
  metric_names: string[];
  points: ResultsMetricSeriesPoint[];
}

export interface StatisticalAnalysisResponse {
  test_type: StatisticalTestType;
  metric_name: string;
  secondary_metric_name: string | null;
  sample_sizes: Record<string, number>;
  statistics: Record<string, number | null>;
  summary: string;
  assumptions: string[];
  warnings: string[];
}

export interface ResearchFindingItem {
  id: string;
  project_id: string;
  experiment_id: string;
  experiment_name: string;
  dataset_id: string | null;
  dataset_name: string | null;
  run_ids: string[];
  title: string;
  summary: string;
  assumptions: string | null;
  limitations: string | null;
  statistical_test: Record<string, unknown> | null;
  created_at: string;
  updated_at: string;
}

export interface ResearchFindingListResponse {
  items: ResearchFindingItem[];
  total: number;
}

export type MemberRole = "owner" | "researcher" | "viewer";
export type ManuscriptStatus = "draft" | "in_review" | "ready_for_submission";
export type SectionType =
  | "abstract"
  | "introduction"
  | "related_work"
  | "methods"
  | "results"
  | "discussion"
  | "conclusion"
  | "appendix"
  | "custom";
export type FigureKind = "figure" | "table";
export type ExportFormat = "markdown" | "latex" | "bibtex" | "html";

export interface UserItem {
  id: string;
  display_name: string;
  email: string | null;
  created_at: string;
  updated_at: string;
}

export interface UserListResponse {
  items: UserItem[];
  total: number;
}

export interface ProjectMemberItem {
  id: string;
  project_id: string;
  user_id: string;
  display_name: string;
  email: string | null;
  role: MemberRole;
  created_at: string;
}

export interface ProjectMemberListResponse {
  items: ProjectMemberItem[];
  total: number;
}

export interface ManuscriptSectionItem {
  id: string;
  manuscript_id: string;
  section_type: SectionType;
  title: string;
  content: string;
  position: number;
  updated_at: string;
}

export interface ManuscriptFigureItem {
  id: string;
  manuscript_id: string;
  kind: FigureKind;
  label: string;
  caption: string;
  experiment_id: string | null;
  experiment_name: string | null;
  dataset_id: string | null;
  dataset_name: string | null;
  artifact_id: string | null;
  artifact_filename: string | null;
  content_markdown: string | null;
  position: number;
  created_at: string;
}

export interface ManuscriptRevisionItem {
  id: string;
  manuscript_id: string;
  version_number: number;
  label: string | null;
  author_name: string;
  snapshot_json: Record<string, unknown>;
  created_at: string;
}

export interface ResolvedReferenceItem {
  ref_number: number;
  bibtex_key: string;
  document_id: string;
  title: string;
  authors: string[];
  publication_year: number | null;
  cited_pages: number[];
}

export interface UnsupportedCitationItem {
  raw_token: string;
  document_id: string;
  section_id: string;
  section_title: string;
  reason: string;
}

export interface CitationVerificationResponse {
  manuscript_id: string;
  resolved_references: ResolvedReferenceItem[];
  unsupported_citations: UnsupportedCitationItem[];
  all_citations_valid: boolean;
}

export interface ManuscriptItem {
  id: string;
  project_id: string;
  title: string;
  target_venue: string | null;
  status: ManuscriptStatus;
  section_count: number;
  figure_count: number;
  revision_count: number;
  created_at: string;
  updated_at: string;
}

export interface ManuscriptDetail extends ManuscriptItem {
  sections: ManuscriptSectionItem[];
  figures: ManuscriptFigureItem[];
  revisions: ManuscriptRevisionItem[];
  citation_audit: CitationVerificationResponse;
}

export interface ManuscriptListResponse {
  items: ManuscriptItem[];
  total: number;
}

export interface BackupSnapshotItem {
  filename: string;
  size_bytes: number;
  created_at: string;
  includes: string[];
}

export interface BackupListResponse {
  items: BackupSnapshotItem[];
  total: number;
}

export interface BackupRestoreResponse {
  restored_from: string;
  pre_restore_backup: string | null;
  restored_folders: string[];
  verified_projects: number;
  verified_documents: number;
}

export type WorkflowType =
  | "single_paper_qa"
  | "multi_paper_synthesis"
  | "paper_comparison"
  | "research_gap_discovery"
  | "literature_review_draft"
  | "studio_advisory";

export type AgentName =
  | "literature_discovery"
  | "paper_analyst"
  | "comparison"
  | "research_gap"
  | "reviewer"
  | "writing"
  | "dataset"
  | "experiment"
  | "analysis";

export type AgentRunStatus =
  | "queued"
  | "running"
  | "waiting_for_approval"
  | "completed"
  | "failed"
  | "cancelled";
export type AgentTaskStatus = "pending" | "running" | "completed" | "failed" | "cancelled";
export type ValidationStatus = "pending" | "passed" | "needs_review" | "failed";

export interface AgentPlanStep {
  step: number;
  agent: AgentName;
  title: string;
  depends_on: number[];
}

export interface AgentTaskItem {
  id: string;
  run_id: string;
  project_id: string;
  agent_name: AgentName;
  title: string;
  task_order: number;
  depends_on: string[];
  target_document_id: string | null;
  input_data: Record<string, unknown>;
  output_data: Record<string, unknown> | null;
  evidence: Record<string, unknown>[];
  status: AgentTaskStatus;
  attempts: number;
  max_attempts: number;
  error_message: string | null;
  started_at: string | null;
  finished_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AgentEventItem {
  id: string;
  run_id: string;
  task_id: string | null;
  event_type: string;
  agent_name: string | null;
  summary: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface AgentRunItem {
  id: string;
  project_id: string;
  workflow_type: WorkflowType;
  request_text: string;
  scope: Record<string, unknown>;
  plan: AgentPlanStep[];
  status: AgentRunStatus;
  validation_status: ValidationStatus;
  provider: string;
  model: string | null;
  result: Record<string, unknown> | null;
  error_message: string | null;
  task_count: number;
  completed_tasks: number;
  failed_tasks: number;
  current_stage?: string | null;
  elapsed_ms?: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  updated_at: string;
}

export interface AgentRunDetail extends AgentRunItem {
  tasks: AgentTaskItem[];
  events: AgentEventItem[];
}

export interface AgentRunLogsResponse {
  run_id: string;
  workflow_type: WorkflowType;
  status: AgentRunStatus;
  current_stage?: string | null;
  elapsed_ms?: number | null;
  error_message: string | null;
  log_lines: string[];
  events: AgentEventItem[];
}

export interface AgentRunListResponse {
  items: AgentRunItem[];
  total: number;
}
