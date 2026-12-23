export function json(status: number, body: unknown) {
  return new Response(JSON.stringify(body), { status })
}

export function fail(status: number, code: string, details: unknown = null) {
  return json(status, { code, message: `Mock: ${code}`, details })
}
