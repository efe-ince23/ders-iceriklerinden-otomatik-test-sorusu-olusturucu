export type QuestionLevel = 'Kolay' | 'Orta' | 'Zor'

export interface HealthResponse {
  status: 'ok'
  service: string
  version: string
  database: 'connected' | 'disconnected'
}

export interface FileMetadata {
  file_id: string
  filename: string
  extension: string
  size_bytes: number
  content_type: string | null
  uploaded_at: string
  unit_count: number
  unit_label: string
  character_count: number
}

export interface FileUploadResponse {
  status: 'uploaded'
  message: string
  file: FileMetadata
}

export interface TopicResponse {
  id: string
  title: string
  summary: string | null
  order_index: number
  level: number
  question_count: number | null
}

export interface TopicListResponse {
  document_id: string
  filename: string
  topics: TopicResponse[]
  total_count: number
}

export interface GenerateQuestionsResponse {
  status: 'connected'
  message: string
  file: FileMetadata
  count: number
  level: QuestionLevel
  questions_ready: boolean
}

export interface QuestionOption {
  id: string
  label: string
  text: string
  is_correct: boolean
}

export interface QuestionDetail {
  id: string
  question_text: string
  difficulty: string
  explanation: string | null
  options: QuestionOption[]
}

export interface QuestionsListResponse {
  document_id: string
  filename: string
  total_questions: number
  difficulty: string
  questions: QuestionDetail[]
}

export interface TestResult {
  total_questions: number
  correct_count: number
  wrong_count: number
  blank_count: number
  score: number
  grade: string
}

export class ApiConnectionError extends Error {
  constructor(message = 'Backend sunucusuna bağlanılamadı. FastAPI servisinin çalıştığından emin olun.') {
    super(message)
    this.name = 'ApiConnectionError'
  }
}

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')

function buildUrl(path: string): string {
  return `${API_BASE_URL}${path}`
}

async function parseJsonDetail(response: Response): Promise<string | null> {
  try {
    const payload = (await response.json()) as { detail?: unknown }
    if (typeof payload.detail === 'string' && payload.detail.trim()) {
      return payload.detail
    }
  } catch {
    // Non-JSON response (for example Vite proxy error when backend is offline).
  }
  return null
}

async function throwResponseError(response: Response): Promise<never> {
  const detail = await parseJsonDetail(response)
  if (!detail && response.status >= 500) {
    throw new ApiConnectionError()
  }
  throw new Error(detail ?? `Sunucu isteği işleyemedi (HTTP ${response.status}).`)
}

async function safeFetch(input: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(input, init)
  } catch (error: unknown) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiConnectionError()
  }
}

export async function checkHealth(signal?: AbortSignal): Promise<HealthResponse> {
  const response = await safeFetch(buildUrl('/api/health'), { signal })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as HealthResponse
}

export async function uploadFile(file: File, signal?: AbortSignal): Promise<FileUploadResponse> {
  const formData = new FormData()
  formData.append('file', file)

  const response = await safeFetch(buildUrl('/api/files/upload'), {
    method: 'POST',
    body: formData,
    signal,
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as FileUploadResponse
}

export async function deleteUploadedFile(fileId: string): Promise<void> {
  const response = await safeFetch(buildUrl(`/api/files/${encodeURIComponent(fileId)}`), {
    method: 'DELETE',
  })
  if (!response.ok && response.status !== 404) {
    await throwResponseError(response)
  }
}

export async function generateQuestions(
  target: { fileId?: string; file?: File },
  count: number,
  level: QuestionLevel,
  topicIds: string[] = [],
): Promise<GenerateQuestionsResponse> {
  const formData = new FormData()
  if (target.fileId) {
    formData.append('file_id', target.fileId)
  } else if (target.file) {
    formData.append('file', target.file)
  }
  formData.append('count', String(count))
  formData.append('level', level)
  if (topicIds.length > 0) {
    formData.append('topic_ids', topicIds.join(','))
  }

  const response = await safeFetch(buildUrl('/api/questions/generate'), {
    method: 'POST',
    body: formData,
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as GenerateQuestionsResponse
}

export async function getTopicsByDocument(documentId: string): Promise<TopicListResponse> {
  const response = await safeFetch(buildUrl(`/api/topics/document/${encodeURIComponent(documentId)}`))
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as TopicListResponse
}

export async function selectTopicsForQuestions(
  documentId: string,
  topicIds: string[],
): Promise<{ status: string; message: string; selected_count: number }> {
  const response = await safeFetch(buildUrl(`/api/topics/document/${encodeURIComponent(documentId)}/select`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(topicIds),
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as { status: string; message: string; selected_count: number }
}

export async function getQuestionsByDocument(documentId: string): Promise<QuestionsListResponse> {
  const response = await safeFetch(buildUrl(`/api/questions/document/${encodeURIComponent(documentId)}`))
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as QuestionsListResponse
}

export interface AuthUser {
  id: string
  full_name: string
  email: string
  role: string
}

export interface AuthResponse {
  user: AuthUser
  token: string
}

export interface HistoryItem {
  test_id: string
  document_id: string
  filename: string
  difficulty: string
  question_count: number
  score: number
  grade: string
  correct_count: number
  wrong_count: number
  blank_count: number
  completed_at: string
}

export interface TestHistoryResponse {
  user_id: string
  total_tests: number
  average_score: number
  history: HistoryItem[]
}

const AUTH_TOKEN_KEY = 'dersmatik_token'

export function getStoredToken(): string | null {
  return localStorage.getItem(AUTH_TOKEN_KEY)
}

export function storeToken(token: string | null): void {
  if (token) {
    localStorage.setItem(AUTH_TOKEN_KEY, token)
  } else {
    localStorage.removeItem(AUTH_TOKEN_KEY)
  }
}

export async function registerUser(fullName: string, email: string, password: string): Promise<AuthResponse> {
  const response = await safeFetch(buildUrl('/api/auth/register'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ full_name: fullName, email, password }),
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as AuthResponse
}

export async function loginUser(email: string, password: string): Promise<AuthResponse> {
  const response = await safeFetch(buildUrl('/api/auth/login'), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email, password }),
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as AuthResponse
}

export async function getCurrentUser(token: string): Promise<AuthUser> {
  const response = await safeFetch(buildUrl(`/api/auth/me?token=${encodeURIComponent(token)}`))
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as AuthUser
}

export async function logoutUser(token: string): Promise<void> {
  await safeFetch(buildUrl(`/api/auth/logout?token=${encodeURIComponent(token)}`), { method: 'POST' }).catch(() => {})
}

export async function getUserHistory(userId: string): Promise<TestHistoryResponse> {
  const response = await safeFetch(buildUrl(`/api/history/user/${encodeURIComponent(userId)}?limit=20`))
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as TestHistoryResponse
}

interface AnswerSubmission {
  question_id: string
  selected_option: number
}

interface TestSubmission {
  answers: AnswerSubmission[]
  token?: string | null
}

export async function deleteQuestions(documentId: string): Promise<void> {
  const response = await safeFetch(buildUrl(`/api/questions/document/${encodeURIComponent(documentId)}`), {
    method: 'DELETE',
  })
  if (!response.ok && response.status !== 404) {
    await throwResponseError(response)
  }
}

export async function getQuestionExplanations(documentId: string): Promise<Record<string, string>> {
  const response = await safeFetch(buildUrl(`/api/questions/document/${encodeURIComponent(documentId)}/explanations`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({}),
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  const data = (await response.json()) as { explanations: Record<string, string> }
  return data.explanations
}

export async function submitTest(documentId: string, answers: AnswerSubmission[]): Promise<TestResult> {
  const token = getStoredToken()
  const response = await safeFetch(buildUrl(`/api/questions/document/${encodeURIComponent(documentId)}/test`), {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ answers, token } as TestSubmission),
  })
  if (!response.ok) {
    await throwResponseError(response)
  }
  return (await response.json()) as TestResult
}
