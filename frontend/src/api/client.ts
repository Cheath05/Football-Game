// Adapted from footsim frontend/src/api/client.ts @124b08b
// The game server's API, on the page's own origin under /api: the server itself serves the built
// page, and the dev server passes /api through to it.

export class ApiError extends Error {
  readonly status: number
  // The game server itself answered, with its own {"detail": "..."}. Something else, such as the
  // dev server when the game server is down, answers without one.
  readonly answered: boolean

  constructor(status: number, message: string, answered = true) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.answered = answered
  }
}

async function request<T>(method: string, path: string, body?: unknown): Promise<T> {
  const response = await fetch(`/api${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
  if (!response.ok) {
    let message = `${response.status} ${response.statusText}`
    let answered = false
    try {
      const data = (await response.json()) as { detail?: unknown }
      if (typeof data.detail === 'string') {
        message = data.detail
        answered = true
      }
    } catch {
      // keep the status text
    }
    throw new ApiError(response.status, message, answered)
  }
  return (await response.json()) as T
}

export const api = {
  get: <T>(path: string) => request<T>('GET', path),
  post: <T>(path: string, body?: unknown) => request<T>('POST', path, body ?? {}),
  put: <T>(path: string, body: unknown) => request<T>('PUT', path, body),
  delete: <T>(path: string) => request<T>('DELETE', path),
}

/** Whether a failed request means the game server can't be reached: no answer at all (fetch
 * rejects with a TypeError), or an answer from something else. */
export function unreachable(error: unknown): boolean {
  return !(error instanceof ApiError && error.answered)
}

/** What to tell the player about a failed request: the server's own message, or that it can't be
 * reached. */
export function errorText(error: unknown): string {
  return error instanceof ApiError && error.answered ? error.message : "Can't reach the game server. Is it running?"
}
